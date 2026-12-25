"""Správa serverov frameworkov: štart, čakanie na zdravie, zastavenie a overené uvoľnenie modelu."""

import json
import os
import signal
import socket
import subprocess
import time
import urllib.parse
import urllib.request

from meranie.pomocne import ROOT, http_json

# ======================================================================
# Správa serverov
# ======================================================================


def health_url(fw):
    """Adresa, na ktorej overime, ze server uz odpoveda"""
    base = fw["base_url"].rstrip("/")
    if fw["api"] == "ollama":
        return base + "/api/tags"

    return base + "/models"


def is_up(fw):
    try:
        with urllib.request.urlopen(health_url(fw), timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def wait_until_up(fw, timeout_s, proc=None):
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        if is_up(fw):
            return True
        if proc is not None and proc.poll() is not None:
            return False  # server skončil (napr. nezmestil sa do pamäte)
        time.sleep(0.25)  # jemnejšie, aby load_time nemal krok 1 s
    return False


class CleanupError(RuntimeError):
    """Ďalší model sa nesmie načítať, kým nie je potvrdené uvoľnenie predošlého."""


def port_in_use(fw):
    """Zisti, ci na adrese frameworku uz nieco bezi"""
    url = urllib.parse.urlparse(fw["base_url"])
    port = url.port
    if port is None:
        if url.scheme == "https":
            port = 443
        else:
            port = 80
    try:
        with socket.create_connection((url.hostname, port), timeout=2):
            return True

    except ConnectionRefusedError:
        return False  # nikto nepocuva na porte, server nie je spusteny
    except OSError as error:
        raise CleanupError(f"Nedá sa overiť port {fw['base_url']}: {error}") from error


def wait_for_release(check, label, timeout_s=30):
    deadline = time.monotonic() + timeout_s
    while not check():
        if time.monotonic() >= deadline:
            raise CleanupError(f"{label}: uvoľnenie nebolo potvrdené do {timeout_s} s")
        time.sleep(0.25)


def process_group_alive(proc):
    """Zisti, ci este bezi server alebo niektory z procesov, ktore spustili"""
    running = proc.poll() is None  # zároveň reapne ukončený priamy proces

    if os.name != "posix":
        return running

    try:
        os.killpg(proc.pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        # macOS to moze kratko vratit, kym procesy zanikaju. Nie je to potvrdenie konca, preto cakame dalej.
        return True


def signal_process_group(proc, sig):
    """Posle signal serveru aj vsetkym procesom, ktore spustil"""

    try:
        if os.name == "posix":
            os.killpg(proc.pid, sig)
        elif sig == signal.SIGTERM:
            proc.terminate()
        else:
            proc.kill()
    except (ProcessLookupError, PermissionError):
        pass


def stop_process_group(proc, timeout_s=20):
    """Reapnúť shell nestačí: počkať na celú vlastnú skupinu vrátane modelového procesu."""
    if proc is None:
        return

    def stopped():
        return not process_group_alive(proc)

    label = f"procesová skupina {proc.pid}"
    if stopped():
        return

    # Najprv SIGTERM
    signal_process_group(proc, signal.SIGTERM)
    try:
        wait_for_release(stopped, label, timeout_s)
        return
    except CleanupError:
        pass

    if stopped():
        return

    # Nakoniec SIGKILL
    signal_process_group(proc, signal.SIGKILL)
    wait_for_release(stopped, label, 5)


def control_command(cmd, timeout_s=60):
    """Riadiace príkazy majú limit; zlyhanie sa nesmie potichu ignorovať."""
    process = subprocess.Popen(
        cmd,
        shell=isinstance(cmd, str),
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )

    try:
        out, error = process.communicate(timeout=timeout_s)
    except BaseException:
        stop_process_group(process)
        raise
    if process.returncode != 0:
        message = error
        if not message:
            message = out
        raise CleanupError(
            f"Príkaz {cmd!r} zlyhal ({process.returncode}): {message.strip()}"
        )
    return out


def loaded_models(fw):
    """Zistí, či framework ešte drží váhy modelov v pamäti"""

    if fw["api"] == "ollama":
        if not port_in_use(fw):
            return []
        payload = http_json(fw["base_url"].rstrip("/") + "/api/ps")
        models = None
        if isinstance(payload, dict):
            models = payload.get("models")
    elif fw["name"] == "lmstudio":
        try:
            models = json.loads(control_command(["lms", "ps", "--json"]))
        except ValueError as error:
            raise CleanupError(
                "lms ps nevrátil platný JSON; pamäť nie je overená"
            ) from error
    else:
        raise CleanupError(f"Nie je známa kontrola načítaných modelov pre {fw['name']}")
    if not isinstance(models, list):
        raise CleanupError(f"{fw['name']}: chýba zoznam načítaných modelov")
    return models


def unload_ollama_model(fw, model):
    """Poziada Ollamu o uvolnenie jedneho modelu z pamate"""
    name = model.get("name") or model.get("model")
    if not name:
        raise CleanupError("Ollama vrátila načítaný model bez názvu")

    response = http_json(
        fw["base_url"].rstrip("/") + "/api/generate",
        {"model": name, "keep_alive": 0, "stream": False},
        timeout=60,
    )

    if not isinstance(response, dict) or response.get("done") is not True:
        raise CleanupError(f"Ollama nepotvrdila uvoľnenie modelu {name}")


def unload_service_models(fw):
    """Ollama/LM Studio môžu držať váhy aj bez aktívnej požiadavky alebo HTTP servera."""
    models = loaded_models(fw)
    if not models:
        return

    print(f"  uvoľňujem {fw['name']}: {len(models)} model(y) z pamäte")
    if fw["api"] == "ollama":
        for model in models:
            unload_ollama_model(fw, model)
    else:
        control_command(["lms", "unload", "--all"])

    def released():
        return not loaded_models(fw)

    wait_for_release(released, fw["name"])


def prepare_frameworks(fws):
    """Pred prvým behom vyprázdniť vybrané služby; cudzí pretrvávajúci server neprevziať."""
    print("Kontrola pamäte pred sériou: najprv uvoľním modely vo vybraných službách.")
    for fw in fws:
        if (
            fw.get("start_cmd")
            and fw.get("start_mode") != "oneshot"
            and port_in_use(fw)
        ):
            raise CleanupError(
                f"Na {fw['base_url']} už beží server {fw['name']}. "
                "Ukonči ho pred testom; skript preberá iba svoje procesy."
            )
    for fw in fws:
        if fw["api"] == "ollama" or fw["name"] == "lmstudio":
            unload_service_models(fw)


def run_start_cmd(fw, log_path):
    """Spusti start_cmd na pozadi, jeho vystup ide do server.log"""
    with open(log_path, "w") as log:
        return subprocess.Popen(
            fw["start_cmd"],
            shell=True,
            stdout=log,
            cwd=ROOT,
            stderr=subprocess.STDOUT,
            start_new_session=True,  # vlastná skupina, aby sa dala celá ukončiť
        )


def prepare_service(fw, log_path, timeout_s):
    """Rezim oneshot (LM Studio): prikaz iba pripravi sluzbu a sam skonci"""

    print(f"  pripravujem službu: {fw['start_cmd']}")
    setup = run_start_cmd(fw, log_path)

    try:
        # pockame na koniec nacitania, aj ked HTTP server uz odpoveda
        code = setup.wait(timeout=timeout_s)
        if code != 0:
            raise RuntimeError(
                f"príprava {fw['name']} skončila s kódom {code} – pozri server.log"
            )
    except BaseException:
        stop_server(fw, setup)
        raise


def start_server(fw, run_dir, timeout_s):
    """Spusti server a pocka, kym odpoveda. Vrati proces, aleno None pri cudzej sluzbe"""
    process = None
    log_path = os.path.join(run_dir, "server.log")

    if fw.get("start_cmd") and fw.get("start_mode") == "oneshot":
        prepare_service(fw, log_path, timeout_s)

    elif fw.get("start_cmd"):
        if port_in_use(fw):
            raise CleanupError(
                f"Port {fw['base_url']} je obsadený; cudzí server nepreberám"
            )
        print(f"  spúšťam: {fw['start_cmd']}")
        process = run_start_cmd(fw, log_path)
    else:
        # Seerver spusta pouzivatel sam
        with open(log_path, "w") as log:
            log.write(
                "# server nespúšťa tento skript (start_cmd chýba) – log je u frameworku "
                "(Ollama: ~/.ollama/logs/server.log)\n"
            )
        if not is_up(fw):
            input(
                f"  Spusti server pre {fw['name']} ({fw['base_url']}) a stlač Enter..."
            )

    try:
        if not wait_until_up(fw, timeout_s, process):
            if process is not None and process.poll() is not None:
                raise RuntimeError(
                    f"server {fw['name']} skončil s kódom {process.returncode} (pozri server.log)"
                )
            raise RuntimeError(
                f"server {fw['name']} neodpovedá na {health_url(fw)} (pozri server.log)"
            )
    except BaseException:
        # Pri chybe nesmie server ostať bežať na pozadí a zaberať pamäť.
        stop_server(fw, process)
        raise
    return process


def stop_server(fw, proc):
    """Vypne server a overi, ze model uz nie je v pamati"""
    is_ollama = fw["api"] == "ollama"
    is_lmstudio = fw["name"] == "lmstudio"

    stop_process_group(proc)
    if is_ollama or is_lmstudio:
        unload_service_models(fw)

    # Ollamu uvolnujme cez API, stop_cmd by mohol zastavit inu jej instanciu
    if fw.get("stop_cmd") and not is_ollama:
        # LM Studio vypiname, iba ak jeho server este bezi
        if not is_lmstudio or port_in_use(fw):
            control_command(fw["stop_cmd"])

    def port_free():
        return not port_in_use(fw)

    # Na volny port cakame, iba ak sme server spustili my
    if fw.get("start_cmd"):
        if fw.get("start_mode") != "oneshot" or is_lmstudio:
            wait_for_release(port_free, f"port {fw['base_url']}")

    time.sleep(3)  # nechat system uvolnit pamat
    print(f"  {fw['name']}: ukončenie a uvoľnenie modelu overené")
