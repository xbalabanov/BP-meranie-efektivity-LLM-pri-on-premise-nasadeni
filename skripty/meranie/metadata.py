"""Metadáta behu do run.json: platforma, verzia skriptu, detaily servera a modelu."""

import hashlib
import json
import os
import platform
import re
import shlex
import socket
import subprocess
import sys

from meranie.pomocne import ROOT, file_sha256, http_json, sh, slug
from meranie.servery import is_up

# ======================================================================
# Metadáta behu (run.json)
# ======================================================================


def platform_info():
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
        info["os"] = f"macOS {sh('sw_vers -productVersion')} ({platform.machine()})"
        info["chip"] = sh("sysctl -n machdep.cpu.brand_string")
        info["gpu"] = info["chip"]  # zjednotená pamäť – GPU je súčasť čipu
        mem = sh("sysctl -n hw.memsize")
        info["ram_gb"] = round(int(mem) / 2**30, 1) if mem and mem.isdigit() else None
        batt = sh("pmset -g batt") or ""
        info["power_source"] = (
            "AC"
            if "AC Power" in batt
            else "battery" if "Battery Power" in batt else None
        )
        m = re.search(r"(\d+)%", batt)
        info["battery_pct"] = int(m.group(1)) if m else None
    else:
        try:
            info["chip"] = next(
                l.split(":", 1)[1].strip()
                for l in open("/proc/cpuinfo")
                if l.startswith("model name")
            )
        except Exception:
            info["chip"] = platform.processor() or None
        try:
            import psutil

            info["ram_gb"] = round(psutil.virtual_memory().total / 2**30, 1)
        except ImportError:
            pass
    nv = sh(
        "nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits"
    )
    if nv and "," in nv:
        name, mem, drv = [x.strip() for x in nv.splitlines()[0].split(",")[:3]]
        info.update(gpu=name, vram_gb=round(float(mem) / 1024, 1), driver=drv)
        m = re.search(r"CUDA Version:\s*([\d.]+)", sh("nvidia-smi") or "")
        info["cuda"] = m.group(1) if m else None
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
            files += sorted(
                f"{entry}/{name}" for name in os.listdir(path) if name.endswith(".py")
            )
        else:
            files.append(entry)
    return files


def script_version():
    files = {rel: file_sha256(os.path.join(ROOT, rel)) for rel in code_files()}
    combined = "".join(f"{rel}\0{digest}\n" for rel, digest in files.items())
    v = {
        "code_sha256": hashlib.sha256(combined.encode()).hexdigest(),
        "files": files,
        # pôvodné kľúče ostávajú kvôli porovnaniu so staršími behmi
        "sha256": files["skripty/compare_frameworks.py"],
        "scoring_sha256": files["skripty/datasety/finqa.py"],
        "booksql_sha256": files["skripty/datasety/booksql.py"],
        "git_commit": None,
        "git_dirty": None,
    }
    q = shlex.quote(ROOT)
    commit = sh(f"git -C {q} rev-parse HEAD")
    if commit:
        v["git_commit"] = commit
        # dirty = neuložené zmeny v kóde alebo konfigurácii (nie nové výsledky)
        v["git_dirty"] = bool(
            subprocess.run(
                f"git -C {q} status --porcelain -- skripty config",
                shell=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
    return v


def ollama_model_blob(name):
    """Cesta ku GGUF súboru modelu v úložisku Ollamy (názov blobu = jeho sha256)."""
    home = os.path.expanduser(
        f"~{os.environ['SUDO_USER']}" if os.environ.get("SUDO_USER") else "~"
    )
    root = os.environ.get("OLLAMA_MODELS") or os.path.join(home, ".ollama", "models")
    base, tag = name.rsplit(":", 1) if ":" in name.split("/")[-1] else (name, "latest")
    parts = base.split("/")
    if len(parts) == 1:
        parts = ["registry.ollama.ai", "library"] + parts
    elif len(parts) == 2:
        parts = ["registry.ollama.ai"] + parts
    try:
        layers = json.load(open(os.path.join(root, "manifests", *parts, tag)))["layers"]
    except Exception:
        return None
    for layer in layers:
        if layer.get("mediaType") == "application/vnd.ollama.image.model":
            return os.path.join(root, "blobs", layer["digest"].replace(":", "-"))
    return None


def server_details(fw):
    """Čo o sebe a modeli povie bežiaci server: verzia, súbor modelu, obsadená pamäť."""
    base = fw["base_url"].rstrip("/")
    d = {
        "version": None,
        "file": None,
        "sha256": None,
        "details": None,
        "memory": None,
        "revision": None,
        "size": None,
    }
    if fw["api"] == "ollama":
        d["version"] = (http_json(base + "/api/version") or {}).get("version")
        show = http_json(base + "/api/show", {"model": fw["model"]}) or {}
        d["details"] = show.get("details")
        ps = http_json(base + "/api/ps") or {}
        d["memory"] = [
            {k: m.get(k) for k in ("name", "size", "size_vram", "context_length")}
            for m in ps.get("models", [])
        ] or None
        blob = ollama_model_blob(fw["model"])
        if blob and os.path.isfile(blob):
            d["file"], d["sha256"] = blob, os.path.basename(blob).split("sha256-")[-1]
    else:
        props = http_json(re.sub(r"/v1$", "", base) + "/props") or {}  # llama.cpp
        d["file"] = props.get("model_path")
        if props.get("build_info"):
            d["version"] = props["build_info"]
        if not d["file"]:
            snap = hf_snapshot(fw["model"])  # mlx-lm a pod.
            if snap:
                d["file"], d["revision"], d["size"] = (
                    snap["path"],
                    snap["revision"],
                    snap["size"],
                )
    return d


def hf_snapshot(repo_id):
    """Model stiahnutý z Hugging Face (napr. mlx-lm): priečinok v HF cache, commit
    repozitára (= presná verzia váh) a veľkosť všetkých súborov. Inak None."""
    if repo_id.count("/") != 1 or os.path.exists(repo_id):
        return None
    home = os.path.expanduser(
        f"~{os.environ['SUDO_USER']}" if os.environ.get("SUDO_USER") else "~"
    )
    hub = os.environ.get("HF_HUB_CACHE") or os.path.join(
        os.environ.get("HF_HOME") or os.path.join(home, ".cache", "huggingface"), "hub"
    )
    repo_dir = os.path.join(hub, "models--" + repo_id.replace("/", "--"))
    try:
        revision = open(os.path.join(repo_dir, "refs", "main")).read().strip()
    except OSError:
        return None
    path = os.path.join(repo_dir, "snapshots", revision)
    size = 0
    for dp, _, fs in os.walk(path):
        for f in fs:
            try:
                size += os.path.getsize(os.path.join(dp, f))  # symlinky do blobs/
            except OSError:
                pass
    return (
        {"path": path, "revision": revision, "size": size}
        if os.path.isdir(path)
        else None
    )


def model_already_loaded(fw):
    """Ollama beží ako služba stále – rozhoduje, či je model v /api/ps.
    Ostatné servery držia model, kým bežia – rozhoduje, či server už odpovedá."""
    if fw["api"] == "ollama":
        ps = http_json(fw["base_url"].rstrip("/") + "/api/ps") or {}
        return any(
            m.get("name") == fw["model"] or m.get("model") == fw["model"]
            for m in ps.get("models", [])
        )
    if fw.get("start_mode") == "oneshot":
        return None  # HTTP služba môže bežať bez načítaného modelu (LM Studio).
    return is_up(fw)
