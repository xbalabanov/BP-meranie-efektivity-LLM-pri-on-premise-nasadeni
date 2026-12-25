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
    """Spusti prikaz a vrati jeho vystup, alebo None (prikaz chyba, chyba, timeout)"""
    if not cmd:
        return None
    try:
        # Prikaz zadany ako text spusta shell, prikaz ako zoznam spusta priamo (bez shellu). Vystup sa zachyti a vrati. Cesty v konfiguracii su relativne ku korenu projektu
        result = subprocess.run(
            cmd,
            shell=isinstance(cmd, str),
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=ROOT,
        )
    except Exception:
        return None

    output = (result.stdout + result.stderr).strip()

    if result.returncode != 0 or output == "":
        return None

    return output


def http_json(url, payload=None, timeout=5):
    """Posle HTTP poziadavku a vrati odpoved ako JSON, alebo None (chyba, timeout)"""
    try:
        # Bez payloadu je GET, s payload je to POST
        data = None
        if payload is not None:
            data = json.dumps(payload).encode()

        request = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"}
        )

        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())

    except Exception:
        return None


def file_sha256(path):
    """Vypocita SHA256 suboru, cize jeho jedinecny odtlacok"""
    digest = hashlib.sha256()

    with open(path, "rb") as file:
        # Model ma niekolko GB, cize ho nacitavame po kusoch
        while True:
            chunk = file.read(8 * MIB)
            if not chunk:
                break
            digest.update(chunk)

    return digest.hexdigest()


HASH_CACHE = os.path.join(ROOT, "model_hashes.json")


def cached_sha256(path):
    """SHA256 suboru, ale ak uz bol vypocitany, ulozi sa do HASH_CACHE a pri dalsom volani sa pouzije z cache"""

    info = os.stat(path)
    key = os.path.realpath(path)

    try:
        with open(HASH_CACHE) as file:
            cache = json.load(file)
    except Exception:
        cache = {}

    # Ulozeny hash je platny, ak sa nezmenila velkost ani cas modifikacie
    entry = cache.get(key)
    if entry:
        same_size = entry.get("size") == info.st_size
        same_mtime = entry.get("mtime") == info.st_mtime
        if same_size and same_mtime:
            return entry["sha256"]

    print(f"  počítam sha256 modelu ({info.st_size / 1e9:.1f} GB, len prvýkrát)...")
    digest = file_sha256(path)
    cache[key] = {"size": info.st_size, "mtime": info.st_mtime, "sha256": digest}
    write_json_atomic(HASH_CACHE, cache)
    return digest


def write_json_atomic(path, obj):
    """Zapise JSON do suboru atomicky, cize nikdy nie je napoly zapisany"""

    # Zapis do docasneho suboru a potom prepisanie cieloveho suboru
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as file:
        json.dump(obj, file, indent=2, ensure_ascii=False)

    os.replace(tmp, path)


def iso(t):
    """Prevod casu na ISO format s casovou zonou"""
    return datetime.datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds")


def show_path(path):
    """Cesta relatívne ku koreňu repozitára, ak je v ňom; inak celá."""
    relative = os.path.relpath(os.path.abspath(path), ROOT)

    if relative.startswith(".."):
        return path  # subor je mimo projektu
    return relative


def slug(s):
    """Upravi text tak, aby sa dal pouziť v nazve priečinka"""

    # Vsetko okrem pismen bez diakritiky, cislic, bodky, _ a - sa nahradi pomlckou

    name = re.sub(r"[^A-Za-z0-9._-]+", "-", str(s))
    name = name.strip("-")

    if name == "":
        return "na"

    return name


def chown_to_sudo_user(path):
    """Pri spustení cez sudo vrátiť súbory používateľovi (inak by patrili rootovi)."""

    uid = os.environ.get("SUDO_UID")
    gid = os.environ.get("SUDO_GID")

    if os.geteuid() != 0 or not uid:
        return  # skript nebezi cez sudo

    paths = [path]
    for folder, subfolders, files in os.walk(path):
        for name in subfolders + files:
            paths.append(os.path.join(folder, name))

    for item in paths:
        try:
            os.chown(item, int(uid), int(gid))
        except OSError:
            pass


def rnd(x, nd):
    """Zaokruhli cislo na nd desatinnych miest. Ak hodnota chyba, vrati None"""
    if isinstance(x, (int, float)):
        return round(x, nd)
    return None
