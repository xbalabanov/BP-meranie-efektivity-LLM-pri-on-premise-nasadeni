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
    """phys_footprint procesu cez libproc (macOS, bez sudo pre procesy používateľa)."""
    if sys.platform != "darwin":
        return None
    try:
        import ctypes, ctypes.util

        class RusageInfoV2(ctypes.Structure):
            _fields_ = (
                [("ri_uuid", ctypes.c_uint8 * 16)]
                + [
                    (n, ctypes.c_uint64)
                    for n in (
                        "ri_user_time",
                        "ri_system_time",
                        "ri_pkg_idle_wkups",
                        "ri_interrupt_wkups",
                        "ri_pageins",
                        "ri_wired_size",
                        "ri_resident_size",
                        "ri_phys_footprint",
                    )
                ]
                + [("ri_rest", ctypes.c_uint64 * 11)]
            )

        lib = ctypes.CDLL(
            ctypes.util.find_library("proc") or "/usr/lib/libSystem.B.dylib",
            use_errno=True,
        )

        def read(pid):
            info = RusageInfoV2()
            if (
                lib.proc_pid_rusage(int(pid), 2, ctypes.byref(info)) != 0
            ):  # 2 = RUSAGE_INFO_V2
                raise OSError(ctypes.get_errno(), "proc_pid_rusage")
            return info.ri_phys_footprint

        return read
    except Exception:
        return None


class Monitor:
    def __init__(
        self,
        path,
        process_names,
        power,
        interval=0.2,
        sensor_interval=1.0,
        enabled=True,
    ):
        self.path, self.interval = path, interval
        self.sensor_interval, self.enabled = sensor_interval, enabled
        self.names = [n.lower() for n in process_names or []]
        self.latest = {}
        self.power_source = None
        self._stop = threading.Event()
        self._thread = None
        self._pm, self._pm_vals = None, {}
        self._nvml = None
        self._procs, self._procs_t = [], 0.0
        self._footprint = None
        self._nvml_energy = True
        self._gpu_t = 0.0
        self.samples = 0
        self.sample_seconds = 0.0
        self.max_sample_seconds = 0.0
        self.sensor_errors = {}
        self.psutil = None
        self._ioreg = False
        if not enabled:
            return
        try:
            import psutil

            self.psutil = psutil
            psutil.cpu_percent(None)  # prvé volanie vracia 0 – „nabije“ počítadlo
        except ImportError:
            self.psutil = None
        try:
            import pynvml

            pynvml.nvmlInit()
            self._nvml = (pynvml, pynvml.nvmlDeviceGetHandleByIndex(0))
            self.power_source = "nvml (GPU)"  # na NVIDIA je výkon k dispozícii vždy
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
        for line in self._pm.stdout:
            m = re.search(r"Combined Power.*?:\s*([\d.]+)\s*mW", line)
            if m:
                self._pm_vals = {
                    **self._pm_vals,
                    "power_w": round(float(m.group(1)) / 1000.0, 3),
                    "power_t": time.time(),
                }
            m = re.search(r"pressure level:\s*(\w+)", line, re.I)
            if m:
                self._pm_vals["thermal_pressure"] = m.group(1).lower()

    def _refresh_procs(self):
        # Aj prázdny zoznam kešovať: chýbajúci proces nesmie vyvolať sken 5×/s.
        now = time.monotonic()
        if now - self._procs_t < 2:
            return True
        self._procs_t, self._procs = now, []
        me = os.getpid()
        try:
            processes = list(self.psutil.process_iter(["name", "cmdline"]))
        except Exception as error:
            self.sensor_errors["processes"] = str(error)
            return False
        found = {}
        for p in processes:
            try:
                name = (p.info["name"] or "").lower()
                cmd = " ".join(p.info["cmdline"] or []).lower()
                if p.pid == me or "compare_frameworks" in cmd:
                    continue  # nepočítať samotný benchmark (--only ollama...)
                if any(n in name or n in cmd for n in self.names):
                    found[p.pid] = p
                    # Potomkovia (Ollama runner, vLLM EngineCore) patria k serveru.
                    for child in p.children(recursive=True):
                        found.setdefault(child.pid, child)
            except Exception:
                continue
        self._procs = list(found.values())
        return True

    def _proc_rss_mb(self):
        if not self._refresh_procs():
            return None
        total, observed = 0, False
        for p in self._procs:
            try:
                total += p.memory_info().rss
                observed = True
            except Exception:
                pass
        return total / MIB if observed else None

    def _proc_footprint_mb(self):
        """Súčet phys_footprint procesov servera (Mac); None, ak nie je čo merať."""
        if not self._footprint or not self._procs:
            return None
        total, observed = 0, False
        for p in self._procs:
            try:
                total += self._footprint(p.pid)
                observed = True
            except OSError as error:
                if (
                    error.errno != 3
                ):  # ESRCH: proces medzitým skončil (vypínanie servera)
                    self.sensor_errors["footprint"] = f"PID {p.pid}: {error}"
            except Exception:
                pass
        return total / MIB if observed else None

    def _proc_gpu_mem_mb(self):
        """VRAM procesov servera na GPU 0 (NVML); None, ak ju ovládač nehlási po procesoch."""
        pynvml, h = self._nvml
        pids = {p.pid for p in self._procs}
        if not pids:
            return None
        used, observed = 0, False
        for info in pynvml.nvmlDeviceGetComputeRunningProcesses(h):
            if info.pid in pids and info.usedGpuMemory is not None:
                used += info.usedGpuMemory
                observed = True
        return used / MIB if observed else None

    def _ioreg_stats(self):
        try:
            result = subprocess.run(
                ["ioreg", "-r", "-d", "1", "-w", "0", "-c", "AGXAccelerator"],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if result.returncode:
                raise RuntimeError(
                    result.stderr.strip() or f"ioreg exit {result.returncode}"
                )
            out = result.stdout
        except Exception as error:
            self.sensor_errors["ioreg"] = str(error)
            return {}

        def val(key):
            m = re.search(rf'"{re.escape(key)}"=(\d+)', out)
            return int(m.group(1)) if m else None

        used, alloc = val("In use system memory"), val("Alloc system memory")
        return {
            "gpu_mem_mb": round(used / MIB, 1) if used is not None else None,
            "gpu_alloc_mb": round(alloc / MIB, 1) if alloc is not None else None,
            "gpu_util": val("Device Utilization %"),
        }

    def _sample(self):
        row = dict.fromkeys(MONITOR_COLS)  # None -> prázdna bunka
        row["t"] = round(time.time(), 3)
        if self.psutil:
            try:
                rss = self._proc_rss_mb()
                row["proc_rss_mb"] = round(rss, 1) if rss is not None else None
                footprint = self._proc_footprint_mb()
                row["proc_footprint_mb"] = (
                    round(footprint, 1) if footprint is not None else None
                )
                row["sys_mem_mb"] = round(self.psutil.virtual_memory().used / MIB, 1)
                row["cpu_util"] = self.psutil.cpu_percent(None)
            except Exception as error:
                self.sensor_errors["psutil"] = str(error)
        if self._nvml:
            pynvml, h = self._nvml
            for key, fn in (
                ("power_w", lambda: pynvml.nvmlDeviceGetPowerUsage(h) / 1000.0),
                ("gpu_mem_mb", lambda: pynvml.nvmlDeviceGetMemoryInfo(h).used / MIB),
                ("gpu_util", lambda: pynvml.nvmlDeviceGetUtilizationRates(h).gpu),
                ("temp_c", lambda: pynvml.nvmlDeviceGetTemperature(h, 0)),
            ):
                try:
                    row[key] = round(fn(), 3)
                except Exception:
                    pass
            if self._nvml_energy:
                try:  # mJ od načítania ovládača; presnejšie než vzorky výkonu
                    row["gpu_energy_j"] = round(
                        pynvml.nvmlDeviceGetTotalEnergyConsumption(h) / 1000.0, 3
                    )
                except Exception as error:
                    self._nvml_energy = False
                    self.sensor_errors["nvml_energy"] = str(error)
            if self.psutil:
                try:
                    vram = self._proc_gpu_mem_mb()
                    row["proc_gpu_mem_mb"] = (
                        round(vram, 1) if vram is not None else None
                    )
                except Exception as error:
                    self.sensor_errors["nvml_processes"] = str(error)
            row["power_t"] = time.time() if row["power_w"] is not None else None
            row["gpu_sample_t"] = time.time()
        elif self._ioreg and time.monotonic() - self._gpu_t >= self.sensor_interval:
            self._gpu_t = time.monotonic()
            row.update(self._ioreg_stats())
            row["gpu_sample_t"] = time.time()
        pm = self._pm_vals
        if time.time() - pm.get("power_t", 0) <= max(1.0, 3 * self.interval):
            row.update(pm)
        return row

    def _loop(self, f):
        w = csv.DictWriter(f, fieldnames=MONITOR_COLS)
        next_t = time.perf_counter()
        while not self._stop.is_set():
            t0 = time.perf_counter()
            try:
                row = self._sample()
            except Exception as error:
                self.sensor_errors["collector"] = str(error)
                row = {"t": time.time()}
            row["sample_duration_s"] = round(time.perf_counter() - t0, 6)
            self.latest = {
                **self.latest,
                **{k: v for k, v in row.items() if v is not None},
            }
            w.writerow(row)
            f.flush()  # pád behu neprepíše už zapísané riadky
            elapsed = time.perf_counter() - t0
            self.samples += 1
            self.sample_seconds += elapsed
            self.max_sample_seconds = max(self.max_sample_seconds, elapsed)
            next_t += self.interval
            if next_t <= time.perf_counter():
                next_t = (
                    time.perf_counter() + self.interval
                )  # žiadne dobiehanie vzoriek v slučke
            self._stop.wait(max(0.0, next_t - time.perf_counter()))

    def start(self):
        f = open(self.path, "w", newline="")
        csv.writer(f).writerow(MONITOR_COLS)
        f.flush()
        self._file = f
        if not self.enabled:
            return
        self._thread = threading.Thread(target=self._loop, args=(f,), daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        self._file.close()
        if self._pm:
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
        if self._nvml:
            try:
                self._nvml[0].nvmlShutdown()
            except Exception:
                pass

    def diagnostics(self):
        return {
            "samples": self.samples,
            "collector_wall_s": round(self.sample_seconds, 6),
            "max_sample_wall_s": round(self.max_sample_seconds, 6),
            "sensor_errors": self.sensor_errors,
            "note": "Čas zberu vrátane čakania na OS; nie je to CPU čas ani odhad spomalenia modelu.",
        }


def keep_sudo_alive(stop):
    """sudo -v platí ~5 min; powermetrics sa spúšťa pri každom behu, preto ho obnovujeme."""
    while not stop.wait(60):
        subprocess.run(
            ["sudo", "-n", "-v"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
