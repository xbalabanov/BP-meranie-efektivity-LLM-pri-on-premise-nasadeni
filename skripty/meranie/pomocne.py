"""Spoločné pomocné funkcie: koreň repozitára, shell, HTTP, hashe, zápis JSON, formátovanie."""

import datetime
import hashlib
import json
import os
import re
import subprocess
import urllib.error
import urllib.request

# Koreň repozitára – cesty fungujú bez ohľadu na to, odkiaľ sa skript spustí.
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

MIB = 2**20


def sh(cmd, timeout=15):
    """Spustí príkaz a vráti jeho výstup, alebo None (príkaz chýba, chyba, timeout)."""
    if not cmd:
        return None
    try:
        r = subprocess.run(
            cmd,
            shell=isinstance(cmd, str),
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=ROOT,
        )  # cesty v configu sú relatívne ku koreňu
    except Exception:
        return None
    out = (r.stdout + r.stderr).strip()
    return out if r.returncode == 0 and out else None


def http_json(url, payload=None, timeout=5):
    try:
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception:
        return None


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 * MIB), b""):
            h.update(chunk)
    return h.hexdigest()


HASH_CACHE = os.path.join(ROOT, "model_hashes.json")


def cached_sha256(path):
    """sha256 viacgigabajtového modelu sa počíta raz; kešuje sa podľa cesty, veľkosti a mtime."""
    st = os.stat(path)
    key = os.path.realpath(path)
    try:
        cache = json.load(open(HASH_CACHE))
    except Exception:
        cache = {}
    e = cache.get(key)
    if e and e.get("size") == st.st_size and e.get("mtime") == st.st_mtime:
        return e["sha256"]
    print(f"  počítam sha256 modelu ({st.st_size / 1e9:.1f} GB, len prvýkrát)...")
    digest = file_sha256(path)
    cache[key] = {"size": st.st_size, "mtime": st.st_mtime, "sha256": digest}
    write_json_atomic(HASH_CACHE, cache)
    return digest


def write_json_atomic(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)  # run.json nikdy nie je napoly zapísaný


def iso(t):
    return datetime.datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds")


def show_path(path):
    """Cesta relatívne ku koreňu repozitára, ak je v ňom; inak celá."""
    rel = os.path.relpath(os.path.abspath(path), ROOT)
    return path if rel.startswith("..") else rel


def slug(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(s)).strip("-") or "na"


def chown_to_sudo_user(path):
    """Pri spustení cez sudo vrátiť súbory používateľovi (inak by patrili rootovi)."""
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if os.geteuid() != 0 or not uid:
        return
    for p in [path] + [
        os.path.join(dp, f) for dp, dns, fs in os.walk(path) for f in dns + fs
    ]:
        try:
            os.chown(p, int(uid), int(gid))
        except OSError:
            pass


def rnd(x, nd):
    return round(x, nd) if isinstance(x, (int, float)) else None
