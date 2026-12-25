"""Monitorovanie počas behu -> monitor.csv (pamäť, výkon, vyťaženie, teplota)."""

import csv
import os
import re
import subprocess
import sys
import threading
import time

from meranie.pomocne import MIB

# ======================================================================
# Monitorovanie -> monitor.csv (jeden riadok každých `interval` s)
# ======================================================================
# Hlavička je rovnaká na všetkých platformách; čo platforma nemá, ostane prázdne.
# Pamäť v MiB. Mac: power_w = CPU+GPU+ANE z powermetrics (nie celý systém),
# gpu_* z ioreg (AGXAccelerator), teplota v °C nie je dostupná -> thermal_pressure.
# Mac proc_footprint_mb = phys_footprint procesov servera (len informatívne: nevidí váhy
# v GPU bufferoch namapovaných zo súboru, preto analyza.py na Macu berie pamäť systému
# nad kľudovým stavom). NVIDIA proc_rss_mb + proc_gpu_mem_mb (VRAM procesov servera,
# nie celej karty). gpu_energy_j = kumulatívne počítadlo NVML.
MONITOR_COLS = [
    "t",
    "power_w",
    "gpu_mem_mb",
    "gpu_alloc_mb",
    "gpu_util",
    "proc_rss_mb",
    "sys_mem_mb",
    "cpu_util",
    "temp_c",
    "thermal_pressure",
    "power_t",
    "gpu_sample_t",
    "sample_duration_s",
    "proc_footprint_mb",
    "proc_gpu_mem_mb",
    "gpu_energy_j",
]


def _footprint_reader():
    """phys_footprint procesu cez libproc (macOS, bez sudo pre procesy používateľa).

    Vráti funkciu read(pid), alebo None, ak sa táto pamäť nedá čítať."""
    if sys.platform != "darwin":
        return None
    try:
        import ctypes
        import ctypes.util

        # Python tuto hodnotu nevie zistit sam, preto volame systemovu funkciu naoisanu v C. trieda opisuje, v akom poradi system udaje vrati.
        class RusageInfoV2(ctypes.Structure):
            _fields_ = [
                ("ri_uuid", ctypes.c_uint8 * 16),
                ("ri_user_time", ctypes.c_uint64),
                ("ri_system_time", ctypes.c_uint64),
                ("ri_pkg_idle_wkups", ctypes.c_uint64),
                ("ri_interrupt_wkups", ctypes.c_uint64),
                ("ri_pageins", ctypes.c_uint64),
                ("ri_wired_size", ctypes.c_uint64),
                ("ri_resident_size", ctypes.c_uint64),
                ("ri_phys_footprint", ctypes.c_uint64),  # iba toto potrebujeme
                ("ri_rest", ctypes.c_uint64 * 11),
            ]

        library = ctypes.util.find_library("proc") or "/usr/lib/libSystem.B.dylib"
        lib = ctypes.CDLL(library, use_errno=True)

        def read(pid):
            info = RusageInfoV2()
            # 2 = RUSAGE_INFO_V2, verzia štruktúry opísanej vyššie
            result = lib.proc_pid_rusage(int(pid), 2, ctypes.byref(info))
            if result != 0:
                raise OSError(ctypes.get_errno(), "proc_pid_rusage")
            return info.ri_phys_footprint

        return read
    except Exception:
        return None


def round_or_none(value):
    """Zaokruhli cislo na 1 desatinnu alebo none"""
    if value is None:
        return None
    return round(value, 1)


def ioreg_value(output, key):
    """Najde vo vypise ioreg hodnotu"""
    match = re.search(rf'"{re.escape(key)}"=(\d+)', output)
    if match:
        return int(match.group(1))
    return None


class Monitor:
    """Počas behu v samostatnom vlakne cita senzory a zapisuje ich do monitor.csv"""

    def __init__(
        self,
        path,
        process_names,
        power,
        interval=0.2,
        sensor_interval=1.0,
        enabled=True,
    ):
        self.path = path
        self.interval = interval  # ako casto zapisujeme do csv (s)
        self.sensor_interval = sensor_interval  # ako často volame pomalsi ioreg (s)
        self.enabled = enabled
        self.names = []  # nazvy procesov, ktore sledujeme
        for name in process_names or []:
            self.names.append(name.lower())

        self.latest = {}  # posledna hodnota kazdeho senzora
        self.power_source = None
        self._stop = threading.Event()
        self._thread = None

        # Zdroje udajov. Co na pocitaci nie je, ostane None alebo False.
        self.psutil = None
        self._nvml = None
        self._nvml_energy = True
        self._ioreg = False
        self._footprint = None
        self._pm = None  # proces powermetrics
        self._pm_vals = {}  # posledne hodnoty z powermetrics

        self._procs = []  # procesy servera
        self._procs_t = 0.0  # kedy sme ich naposledy hladali
        self._gpu_t = 0.0  # kedy sme naposledy volali ioreg

        # Údaje o samotnom merani, idu do run.json.
        self.samples = 0
        self.sample_seconds = 0.0
        self.max_sample_seconds = 0.0
        self.sensor_errors = {}

        if enabled:
            self._open_sensors(power)

    def _open_sensors(self, power):
        """Zistí, ktore zdroje údajov sú na tomto počitači dostupné."""
        try:
            import psutil

            self.psutil = psutil
            psutil.cpu_percent(
                None
            )  # prve volanie vracia 0.0, preto ho volame hned na zaciatku
        except ImportError:
            self.psutil = None

        try:
            import pynvml

            pynvml.nvmlInit()
            gpu = pynvml.nvmlDeviceGetHandleByIndex(0)  # meriame iba GPU 0
            self._nvml = (pynvml, gpu)
            self.power_source = "nvml (GPU)"  # na NVIDIA je vykon k dispozicii vždy
        except Exception:
            pass

        self._ioreg = sys.platform == "darwin" and self._nvml is None
        self._footprint = _footprint_reader()

        if power and sys.platform == "darwin":
            try:
                self._start_powermetrics()
            except OSError as error:
                self.sensor_errors["powermetrics"] = str(error)
        elif power and self._nvml is None:
            print("  ⚠ --power: na tejto platforme nie je zdroj merania výkonu")

    def _start_powermetrics(self):
        """Spusti powermetrics na Macu, aby sme mali vykon CPU+GPU+ANE."""
        cmd = [
            "powermetrics",
            "--samplers",
            "cpu_power,gpu_power,thermal",
            "-i",
            str(int(self.interval * 1000)),
            "--buffer-size",
            "1",
        ]
        if os.geteuid() != 0:
            cmd = ["sudo", "-n"] + cmd  # heslo sa zadalo raz na začiatku (sudo -v)
        self._pm = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        self.power_source = "powermetrics (CPU+GPU+ANE)"
        threading.Thread(target=self._read_powermetrics, daemon=True).start()

    def _read_powermetrics(self):
        """Bezi vo vlastnom vlakne a z vypisu powermetrics vybera hodnoty"""

        for line in self._pm.stdout:
            match = re.search(r"Combined Power.*?:\s*([\d.]+)\s*mW", line)
            if match:
                # Zmenime kopiu slovnika, aby sa zmeny prejavili atomicky, a ulozime uz fianlne hodnoty.
                values = dict(self._pm_vals)
                values["power_w"] = round(float(match.group(1)) / 1000.0, 3)
                values["power_t"] = time.time()
                self._pm_vals = values

            match = re.search(r"pressure level:\s*(\w+)", line, re.I)
            if match:
                self._pm_vals["thermal_pressure"] = match.group(1).lower()

    def _is_server(self, name, cmd):
        """Zisti, ci proces patri k serveru, ktory sledujeme."""
        for server_name in self.names:
            if server_name in name or server_name in cmd:
                return True
        return False

    def _refresh_procs(self):
        """Najde procesy servera, najviac raz za 2 sekundy. Pri chybe vrati False."""
        # Cas ulozime aj pri neuspechu, aby sme procesy nehladali pri kazdom riadku
        now = time.monotonic()
        if now - self._procs_t < 2:
            return True

        self._procs_t = now
        self._procs = []

        try:
            processes = list(self.psutil.process_iter(["name", "cmdline"]))
        except Exception as error:
            self.sensor_errors["processes"] = str(error)
            return False

        found = {}  # Kluc je PID
        for process in processes:
            try:
                name = (process.info["name"] or "").lower()
                cmd = " ".join(process.info["cmdline"] or []).lower()
                if process.pid == os.getpid() or "compare_frameworks" in cmd:
                    continue  # nepozerame vlastny proces ani porovnavanie frameworkov
                if self._is_server(name, cmd):
                    found[process.pid] = process
                    # Potomky procesov servera, aby sme mali aj tie, ktore sa spustili ako child procesy
                    for child in process.children(recursive=True):
                        if child.pid not in found:
                            found[child.pid] = child
            except Exception:
                continue

        self._procs = list(found.values())

        return True

    def _proc_rss_mb(self):
        """Sucet RAM rpocesov servera (psutil); None, ak sa nepodarilo zistit procesy"""
        if not self._refresh_procs():
            return None

        total = 0
        observed = False
        for process in self._procs:
            try:
                total += process.memory_info().rss
                observed = True
            except Exception:
                pass

        if not observed:
            return None

        return total / MIB

    def _proc_footprint_mb(self):
        """Sucet phys_footprint procesov servera (macOS); None, ak sa nepodarilo zistit procesy"""

        if not self._footprint or not self._procs:
            return None

        total = 0
        observed = False
        for process in self._procs:
            try:
                total += self._footprint(process.pid)
                observed = True
            except OSError as error:
                # Chyba 3 (ESRCH): proces medzitým skončil, to je v poriadku.
                if error.errno != 3:
                    self.sensor_errors["footprint"] = f"PID {process.pid}: {error}"
            except Exception:
                pass

        if not observed:
            return None

        return total / MIB

    def _proc_gpu_mem_mb(self):
        """Sucet VRAM procesov servera na GPU 0 (NVML); None, ak ju ovladac nehlasi po procesoch."""

        pynvml, gpu = self._nvml
        pids = []
        for process in self._procs:
            pids.append(process.pid)
        if not pids:
            return None

        total = 0
        observed = False
        for info in pynvml.nvmlDeviceGetComputeRunningProcesses(gpu):
            # Na zdielanom serveri mozu na karte bezat aj cudzie procesy, tie nepocitame.
            if info.pid in pids and info.usedGpuMemory is not None:
                total += info.usedGpuMemory
                observed = True

        if not observed:
            return None

        return total / MIB

    def _ioreg_stats(self):
        """Pamat a vytazenie GPU an Macu z prikazu ioreg"""

        try:
            result = subprocess.run(
                ["ioreg", "-r", "-d", "1", "-w", "0", "-c", "AGXAccelerator"],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if result.returncode != 0:
                message = result.stderr.strip() or f"ioreg exit {result.returncode}"
                raise RuntimeError(message)
        except Exception as error:
            self.sensor_errors["ioreg"] = str(error)
            return {}

        used = ioreg_value(result.stdout, "In use system memory")
        alloc = ioreg_value(result.stdout, "Alloc system memory")

        if used is not None:
            used = used / MIB
        if alloc is not None:
            alloc = alloc / MIB

        return {
            "gpu_mem_mb": round_or_none(used),
            "gpu_alloc_mb": round_or_none(alloc),
            "gpu_util": ioreg_value(result.stdout, "Device Utilization %"),
        }

    def _add_psutil(self, row):
        """Doplni pamat procesov servera, pamat systemu a vytazenie CPU"""

        try:
            # RSS musi byt prve, lebo zaroven obnovi zoznam procesov
            row["proc_rss_mb"] = round_or_none(self._proc_rss_mb())
            row["proc_footprint_mb"] = round_or_none(self._proc_footprint_mb())
            row["sys_mem_mb"] = round(self.psutil.virtual_memory().used / MIB, 1)
            row["cpu_util"] = self.psutil.cpu_percent(None)
        except Exception as error:
            self.sensor_errors["psutil"] = str(error)

    def _read_nvml(self, column):
        """Precita z karty NVIDIA hodnotu pre jeden stlpec."""

        pynvml, gpu = self._nvml

        if column == "power_w":
            return pynvml.nvmlDeviceGetPowerUsage(gpu) / 1000.0  # mW na W
        if column == "gpu_mem_mb":
            return pynvml.nvmlDeviceGetMemoryInfo(gpu).used / MIB
        if column == "gpu_util":
            return pynvml.nvmlDeviceGetUtilizationRates(gpu).gpu

        return pynvml.nvmlDeviceGetTemperature(gpu, 0)  # temp_c, 0 = senzor GPU

    def _add_nvidia(self, row):
        """Doplni vykon, pamät, vytazenie, teplotu a energiu karty NVIDIA."""

        for column in ("power_w", "gpu_mem_mb", "gpu_util", "temp_c"):
            try:
                row[column] = round(self._read_nvml(column), 3)
            except Exception:
                pass  # jedna chýbajúca hodnota nesmie zahodiť ostatné

        if self._nvml_energy:
            pynvml, gpu = self._nvml
            try:
                # Pocitadlo od nacitania ovladaca, presnejsie nez vzorky vykonu
                energy = pynvml.nvmlDeviceGetTotalEnergyConsumption(gpu)
                row["gpu_energy_j"] = round(energy / 1000.0, 3)  # mJ na J
            except Exception as error:
                self._nvml_energy = False  # karta ho nepodporuje, viac neskusame
                self.sensor_errors["nvml_energy"] = str(error)

        if self.psutil:
            try:
                row["proc_gpu_mem_mb"] = round_or_none(self._proc_gpu_mem_mb())
            except Exception as error:
                self.sensor_errors["nvml_processes"] = str(error)

        if row["power_w"] is not None:
            row["power_t"] = time.time()
        row["gpu_sample_t"] = time.time()

    def _add_ioreg(self, row):
        """Doplni udaje o GPU na Macu, najviac raz za `sensor_interval` sekund"""

        if time.monotonic() - self._gpu_t < self.sensor_interval:
            return

        self._gpu_t = time.monotonic()
        row.update(self._ioreg_stats())
        row["gpu_sample_t"] = time.time()

    def _add_powermetrics(self, row):
        """Doplni spotrebu z powermetrics, ale len ak su hodnoty dostatocne aktualne"""

        values = self._pm_vals

        age = time.time() - values.get("power_t", 0)
        if age <= max(1.0, 3 * self.interval):
            row.update(values)

    def _sample(self):
        """Precita vsetky senzory a vrati riadok pre monitor.csv"""

        row = {}

        for column in MONITOR_COLS:
            row[column] = None  # None = praazdna bunka
        row["t"] = round(time.time(), 3)

        if self.psutil:
            self._add_psutil(row)
        if self._nvml:
            self._add_nvidia(row)
        elif self._ioreg:
            self._add_ioreg(row)
        self._add_powermetrics(row)

        return row

    def _loop(self, file):
        """Bezi vo vlastnom vlakne kazdych `interval` sekund a zapisuje riadky do monitor.csv"""

        writer = csv.DictWriter(file, fieldnames=MONITOR_COLS)
        next_t = time.perf_counter()

        while not self._stop.is_set():
            start = time.perf_counter()

            try:
                row = self._sample()
            except Exception as error:
                self.sensor_errors["collector"] = str(error)
                row = {"t": time.time()}
            row["sample_duration_s"] = round(time.perf_counter() - start, 6)

            # Menime kopiu slovnika, aby sa zmeny prejavili atomicky, a ulozime uz fianlne hodnoty
            latest = dict(self.latest)
            for column in row:
                if row[column] is not None:
                    latest[column] = row[column]
            self.latest = latest

            writer.writerow(row)
            file.flush()  # zapisane riadky ostanu aj pri preruseni behu

            elapsed = time.perf_counter() - start
            self.samples += 1
            self.sample_seconds += elapsed
            self.max_sample_seconds = max(self.max_sample_seconds, elapsed)

            # Ak citanie trvalo dlhsie ako interval, zmeskane riadky nedobiehame
            next_t += self.interval
            if next_t <= time.perf_counter():
                next_t = time.perf_counter() + self.interval
            self._stop.wait(max(0.0, next_t - time.perf_counter()))

    def start(self):
        """Vytvori monitor.csv s hlavickou a spusti meranie."""

        self._file = open(self.path, "w", newline="")
        csv.writer(self._file).writerow(MONITOR_COLS)
        self._file.flush()

        if not self.enabled:
            return

        self._thread = threading.Thread(
            target=self._loop, args=(self._file,), daemon=True
        )

        self._thread.start()

    def _stop_powermetrics(self):
        """Ukonci powermetrics; ak skoncil sam skôr, zapise to ako chybu."""

        if self._pm.poll() is not None:
            self.sensor_errors["powermetrics"] = (
                f"proces skončil pred koncom merania: {self._pm.returncode}"
            )

        self._pm.terminate()

        try:
            self._pm.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self._pm.kill()
            self._pm.wait()

    def stop(self):
        """Zastavi meranie a zavrie vsetky zdroje udajov"""

        self._stop.set()

        if self._thread:
            self._thread.join(timeout=5)
        self._file.close()

        if self._pm:
            self._stop_powermetrics()
        if self._nvml:
            pynvml, gpu = self._nvml
            try:
                pynvml.nvmlShutdown()
            except Exception:
                pass

    def diagnostics(self):
        """Vrati slovnik s diagnostikou merania, idu do run.json"""

        return {
            "samples": self.samples,
            "collector_wall_s": round(self.sample_seconds, 6),
            "max_sample_wall_s": round(self.max_sample_seconds, 6),
            "sensor_errors": self.sensor_errors,
            "note": "Čas zberu vrátane čakania na OS; nie je to CPU čas ani odhad spomalenia modelu.",
        }


def keep_sudo_alive(stop):
    """sudo -v plati ~5 min; powermetrics sa spusta pri kazdom behu, preto ho obnovujeme."""

    while not stop.wait(60):
        subprocess.run(
            ["sudo", "-n", "-v"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
