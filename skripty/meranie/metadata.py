"""Metadáta behu do run.json: platforma, verzia skriptu, detaily servera a modelu."""

import hashlib
import json
import os
import platform
import re
import socket
import sys

from meranie.pomocne import ROOT, file_sha256, http_json, sh, slug
from meranie.servery import is_up

# ======================================================================
# Metadáta behu (run.json)
# ======================================================================


def add_mac_info(info):
    """Doplni udaje o macu"""
    info["os"] = f"macOS {sh('sw_vers -productVersion')} ({platform.machine()})"
    info["chip"] = sh("sysctl -n machdep.cpu.brand_string")
    info["gpu"] = info["chip"]  # zjednotená pamäť, GPU je súčasť čipu

    memory = sh("sysctl -n hw.memsize")
    if memory and memory.isdigit():
        info["ram_gb"] = round(int(memory) / 2**30, 1)  # bajty na GB

    # Napájanie zapisujeme, lebo na batérii môže byť Mac pomalší.
    battery = sh("pmset -g batt") or ""
    if "AC Power" in battery:
        info["power_source"] = "AC"
    elif "Battery Power" in battery:
        info["power_source"] = "battery"

    info["battery_pct"] = None
    match = re.search(r"(\d+)%", battery)
    if match:
        info["battery_pct"] = int(match.group(1))


def linux_cpu_name():
    """Názov procesora z /proc/cpuinfo."""
    try:
        with open("/proc/cpuinfo") as file:
            for line in file:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except Exception:
        pass  # súbor sa nedá prečítať, skúsime náhradný spôsob
    return platform.processor() or None


def add_linux_info(info):
    """Doplní procesor a RAM na Linuxe."""
    info["chip"] = linux_cpu_name()
    try:
        import psutil  # nepovinná knižnica, nemusí byť nainštalovaná

        info["ram_gb"] = round(psutil.virtual_memory().total / 2**30, 1)
    except ImportError:
        pass


def add_nvidia_info(info):
    """Doplní údaje o grafickej karte NVIDIA, ak v počítači je."""
    output = sh(
        "nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits"
    )
    if not output or "," not in output:
        return

    # Každá karta má vlastný riadok, berieme prvú (GPU 0).
    parts = output.splitlines()[0].split(",")
    info["gpu"] = parts[0].strip()
    info["vram_gb"] = round(float(parts[1]) / 1024, 1)  # MB na GB
    info["driver"] = parts[2].strip()

    match = re.search(r"CUDA Version:\s*([\d.]+)", sh("nvidia-smi") or "")
    if match:
        info["cuda"] = match.group(1)


def platform_info():
    """Údaje o počítači, na ktorom meranie beží."""
    info = {
        "hostname": socket.gethostname(),
        "os": platform.platform(),
        "python": platform.python_version(),
        "chip": None,
        "gpu": None,
        "vram_gb": None,
        "ram_gb": None,
        "driver": None,
        "cuda": None,
        "power_source": None,
    }

    if sys.platform == "darwin":
        add_mac_info(info)
    else:
        add_linux_info(info)
    add_nvidia_info(info)

    return info


def platform_slug(info):
    m = re.search(r"RTX\s*(\d{4})", info.get("gpu") or "")
    if m:
        return f"rtx{m.group(1)}"
    m = re.search(r"Apple (M\d+(?: \w+)?)", info.get("chip") or "")
    if m:
        return slug(m.group(1).lower())
    return slug(info["hostname"].split(".")[0].lower())


# Kód, ktorý ovplyvňuje meranie; jeho hash ide do run.json (script_version).
MERANY_KOD = ("skripty/compare_frameworks.py", "skripty/meranie", "skripty/datasety")


def code_files():
    """Relatívne cesty všetkých .py súborov meraného kódu, zoradené."""
    files = []

    for entry in MERANY_KOD:
        path = os.path.join(ROOT, entry)

        if os.path.isdir(path):
            # Zoradenie je dolezite, ine poradie by davalo iny hash
            for name in sorted(os.listdir(path)):
                if name.endswith(".py"):
                    files.append(f"{entry}/{name}")
        else:
            files.append(entry)

    return files


def script_version():
    """Presná verzia kódu, ktorým sa meralo: hashe všetkých meraných súborov."""

    files = {}
    combined = ""

    for name in code_files():
        digest = file_sha256(os.path.join(ROOT, name))
        files[name] = digest
        combined += f"{name}\0{digest}\n"

    return {
        # Jeden hash za celý kód, podľa neho analýza páruje opakovania.
        "code_sha256": hashlib.sha256(combined.encode()).hexdigest(),
        "files": files,
        # pôvodné kľúče ostávajú kvôli porovnaniu so staršími behmi
        "sha256": files["skripty/compare_frameworks.py"],
        "scoring_sha256": files["skripty/datasety/finqa.py"],
        "booksql_sha256": files["skripty/datasety/booksql.py"],
    }


def user_home():
    """Domovsky priecinok pouzivatela, aj ked je skript spusteny cez sudo"""

    sudo_user = os.environ.get("SUDO_USER")
    if sudo_user:
        # Pri sudo by "~" ukazovalo na roota, modely ma ale povodny pouzivatel
        return os.path.expanduser(f"~{sudo_user}")
    return os.path.expanduser("~")


def ollama_model_blob(name):
    """Cesta ku GGUF suboru modelu v ulozisku Ollamy (nazov bloku = jeho sha256)"""
    root = os.environ.get("OLLAMA_MODELS")
    if not root:
        root = os.path.join(user_home(), ".ollama", "models")

    # Nazov "model:tag" rozdelime. Dvojbodku hladame len za poslednym lomitkom, lebo moze byt aj v adrese servera
    if ":" in name.split("/")[-1]:
        base, tag = name.rsplit(":", 1)
    else:
        base = name
        tag = "latest"

    # Doplnime casti ktore Ollama v kratkom nazve vynechava
    parts = base.split("/")
    if len(parts) == 1:
        parts = ["registry.ollama.ai", "library"] + parts
    elif len(parts) == 2:
        parts = ["registry.ollama.ai"] + parts

    # Manifest je zoznam suvorov z ktorych sa model sklada
    manifest_path = os.path.join(root, "manifests", *parts, tag)
    try:
        with open(manifest_path) as file:
            layers = json.load(file)["layers"]
    except Exception:
        return None

    for layer in layers:
        if layer.get("mediaType") == "application/vnd.ollama.image.model":
            return os.path.join(root, "blobs", layer["digest"].replace(":", "-"))
    return None


def add_ollama_details(fw, base, details):
    """Doplni verziu Ollamy, detaily modelu a obsadenu pamat"""
    version = http_json(base + "/api/version") or {}
    details["version"] = version.get("version")

    show = http_json(base + "/api/show", {"model": fw["model"]}) or {}
    details["details"] = show.get("details")

    running = http_json(base + "/api/ps") or {}
    memory = []
    for model in running.get("models", []):
        memory.append(
            {
                "name": model.get("name"),
                "size": model.get("size"),
                "size_vram": model.get("size_vram"),
                "context_length": model.get("context_length"),
            }
        )
    if memory:
        details["memory"] = memory

    blob = ollama_model_blob(fw["model"])
    if blob and os.path.isfile(blob):
        details["file"] = blob
        # Hash netreba pocitat z obsahu suboru, lebo Ollama ho uz pouziva ako nazov bloku
        details["sha256"] = os.path.basename(blob).split("sha256-")[-1]


def add_openai_details(fw, base, details):
    """Doplni verziu a subor modelu pre llama.cpp, MLX-LM a podobne"""
    # /props pozna iba llama.cpp a nie je pod adresou /v1.
    props = http_json(re.sub(r"/v1$", "", base) + "/props") or {}
    details["file"] = props.get("model_path")
    if props.get("build_info"):
        details["version"] = props["build_info"]

    if not details["file"]:
        # Ostatne frameworky (mlx-lm a pod.): model hladame v Hugging Face cache.
        snapshot = hf_snapshot(fw["model"])
        if snapshot:
            details["file"] = snapshot["path"]
            details["revision"] = snapshot["revision"]
            details["size"] = snapshot["size"]


def server_details(fw):
    """Co o sebe a modeli povie beziaci server: verzia, subor modelu a obsadenu pamat"""
    base = fw["base_url"].rstrip("/")

    details = {
        "version": None,
        "file": None,
        "sha256": None,
        "details": None,
        "memory": None,
        "revision": None,
        "size": None,
    }

    if fw["api"] == "ollama":
        add_ollama_details(fw, base, details)
    else:
        add_openai_details(fw, base, details)
    return details


def hf_snapshot(repo_id):
    """Model stiahnuty z Hugging Face(napr. mlx.lm). Priecinok v HF cache, commit repozitara a velkost vsetkych suborov. Inak None"""
    # Názov repozitara ma tvar "autor/model". Existujuca cesta je lokalny model.
    if repo_id.count("/") != 1 or os.path.exists(repo_id):
        return None

    # Umiestnenie cache sa da zmenit dvomi premennymi prostredia
    hub = os.environ.get("HF_HUB_CACHE")
    if not hub:
        hf_home = os.environ.get("HF_HOME")
        if not hf_home:
            hf_home = os.path.join(user_home(), ".cache", "huggingface")
        hub = os.path.join(hf_home, "hub")

    repo_dir = os.path.join(hub, "models--" + repo_id.replace("/", "--"))
    try:
        with open(os.path.join(repo_dir, "refs", "main")) as file:
            revision = file.read().strip()
    except OSError:
        return None

    path = os.path.join(repo_dir, "snapshots", revision)
    if not os.path.isdir(path):
        return None

    # Scitame velkost suborov vo vsetkych podpriecinkoch
    size = 0
    for folder, subfolders, names in os.walk(path):
        for name in names:
            try:
                size += os.path.getsize(os.path.join(folder, name))
            except OSError:
                pass  # odkaz na súbor, ktorý už neexistuje
    return {"path": path, "revision": revision, "size": size}


def model_already_loaded(fw):
    """Ollama bezi ako sluzba stale - rozhoduje, ci je model v /api/ps. Ostatne servery drzia model, kym bezia - rozhoduje, ci server uz odpoveda"""
    if fw["api"] == "ollama":
        running = http_json(fw["base_url"].rstrip("/") + "/api/ps") or {}
        for model in running.get("models", []):
            if model.get("name") == fw["model"] or model.get("model") == fw["model"]:
                return True
        return False
    if fw.get("start_mode") == "oneshot":
        return None  # HTTP služba môže bežať bez načítaného modelu (LM Studio).
    return is_up(fw)
