"""Správa serverov frameworkov: štart, čakanie na zdravie, zastavenie a overené uvoľnenie modelu."""

import json
import os
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request

from meranie.pomocne import ROOT, http_json


# ======================================================================
# Správa serverov
# ======================================================================
def health_url(fw):
    base = fw["base_url"].rstrip("/")
    return base + ("/api/tags" if fw["api"] == "ollama" else "/models")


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
    url = urllib.parse.urlparse(fw["base_url"])
    try:
        with socket.create_connection(
            (url.hostname, url.port or (443 if url.scheme == "https" else 80)),
            timeout=2,
        ):
            return True
    except ConnectionRefusedError:
        return False
    except OSError as error:
        raise CleanupError(f"Nedá sa overiť port {fw['base_url']}: {error}") from error


def wait_for_release(check, label, timeout_s=30):
    deadline = time.monotonic() + timeout_s
    while not check():
        if time.monotonic() >= deadline:
            raise CleanupError(f"{label}: uvoľnenie nebolo potvrdené do {timeout_s} s")
        time.sleep(0.25)


def stop_process_group(proc, timeout_s=20):
    """Reapnúť shell nestačí: počkať na celú vlastnú skupinu vrátane modelového procesu."""
    if proc is None:
        return

    def alive():
        running = proc.poll() is None  # zároveň reapne ukončený priamy proces
        if os.name != "posix":
            return running
        try:
            os.killpg(proc.pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            # macOS môže počas zániku osirelých potomkov krátko vrátiť EPERM.
            # Neznámy stav nie je potvrdenie ukončenia; počkať na ESRCH.
            return True

    for sig, timeout in ((signal.SIGTERM, timeout_s), (signal.SIGKILL, 5)):
        if not alive():
            return
        try:
            if os.name == "posix":
                os.killpg(proc.pid, sig)
            elif sig == signal.SIGTERM:
                proc.terminate()
            else:
                proc.kill()
        except (ProcessLookupError, PermissionError):
            pass
        try:
            wait_for_release(
                lambda: not alive(), f"procesová skupina {proc.pid}", timeout
            )
            return
        except CleanupError:
            if sig == signal.SIGKILL:
                raise


def control_command(cmd, timeout_s=60):
    """Riadiace príkazy majú limit; zlyhanie sa nesmie potichu ignorovať."""
    proc = subprocess.Popen(
        cmd,
        shell=isinstance(cmd, str),
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(timeout=timeout_s)
    except BaseException:
        stop_process_group(proc)
        raise
    if proc.returncode:
        raise CleanupError(
            f"Príkaz {cmd!r} zlyhal ({proc.returncode}): {(err or out).strip()}"
        )
    return out


def loaded_models(fw):
    if fw["api"] == "ollama":
        if not port_in_use(fw):
            return []
        payload = http_json(fw["base_url"].rstrip("/") + "/api/ps")
        models = payload.get("models") if isinstance(payload, dict) else None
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


def unload_service_models(fw):
    """Ollama/LM Studio môžu držať váhy aj bez aktívnej požiadavky alebo HTTP servera."""
    models = loaded_models(fw)
    if models:
        print(f"  uvoľňujem {fw['name']}: {len(models)} model(y) z pamäte")
        if fw["api"] == "ollama":
            for model in models:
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
        else:
            control_command(["lms", "unload", "--all"])
        wait_for_release(lambda: not loaded_models(fw), fw["name"])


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


def start_server(fw, run_dir, timeout_s):
    proc = None
    log_path = os.path.join(run_dir, "server.log")
    if fw.get("start_cmd") and fw.get("start_mode") == "oneshot":
        # lms load/server start riadia samostatnú službu a po úspechu skončia.
        # Vždy počkať na dokončenie načítania, aj keď HTTP server už odpovedá.
        print(f"  pripravujem službu: {fw['start_cmd']}")
        with open(log_path, "w") as log:
            setup = subprocess.Popen(
                fw["start_cmd"],
                shell=True,
                stdout=log,
                cwd=ROOT,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        try:
            code = setup.wait(timeout=timeout_s)
            if code:
                raise RuntimeError(
                    f"príprava {fw['name']} skončila s kódom {code} – pozri server.log"
                )
        except BaseException:
            stop_server(fw, setup)
            raise
    elif fw.get("start_cmd"):
        if port_in_use(fw):
            raise CleanupError(
                f"Port {fw['base_url']} je obsadený; cudzí server nepreberám"
            )
        with open(log_path, "w") as log:
            print(f"  spúšťam: {fw['start_cmd']}")
            proc = subprocess.Popen(
                fw["start_cmd"],
                shell=True,
                stdout=log,
                cwd=ROOT,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
    else:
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
        if not wait_until_up(fw, timeout_s, proc):
            if proc is not None and proc.poll() is not None:
                raise RuntimeError(
                    f"server {fw['name']} skončil s kódom {proc.returncode} (pozri server.log)"
                )
            raise RuntimeError(
                f"server {fw['name']} neodpovedá na {health_url(fw)} (pozri server.log)"
            )
    except BaseException:
        # Pri chybe sa proc nevráti volajúcemu; nesmie tu zostať načítavať váhy na pozadí.
        stop_server(fw, proc)
        raise
    return proc


def stop_server(fw, proc):
    stop_process_group(proc)
    if fw["api"] == "ollama" or fw["name"] == "lmstudio":
        unload_service_models(fw)
    # Ollama sa vyloží cez API správneho base_url; CLI by mohlo riadiť iný daemon.
    if fw.get("stop_cmd") and fw["api"] != "ollama":
        if fw["name"] != "lmstudio" or port_in_use(fw):
            control_command(fw["stop_cmd"])
    if fw.get("start_cmd") and (
        fw.get("start_mode") != "oneshot" or fw["name"] == "lmstudio"
    ):
        wait_for_release(lambda: not port_in_use(fw), f"port {fw['base_url']}")
    time.sleep(3)  # nechať systém uvoľniť pamäť
    print(f"  {fw['name']}: ukončenie a uvoľnenie modelu overené")
