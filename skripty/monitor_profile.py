#!/usr/bin/env python3
"""Krátky profil zberača bez modelu a bez sudo; neodhaduje spomalenie inferencie."""

import argparse
import json
import math
from pathlib import Path
import tempfile
import time

from meranie.monitor import Monitor


def profile(seconds, sensor_interval, enabled=True):
    with tempfile.TemporaryDirectory() as tmp:
        cpu_start, wall_start = time.process_time(), time.perf_counter()
        mon = Monitor(
            Path(tmp) / "monitor.csv",
            ["ollama", "llama-server", "mlx_lm.server"],
            power=False,
            sensor_interval=sensor_interval,
            enabled=enabled,
        )
        calls = [0]
        original = mon._ioreg_stats

        def counted():
            calls[0] += 1
            return original()

        mon._ioreg_stats = counted
        mon.start()
        try:
            time.sleep(seconds)
        finally:
            mon.stop()
        elapsed = time.perf_counter() - wall_start
        return {
            "monitor_enabled": enabled,
            "sensor_interval_s": sensor_interval,
            "wall_s": round(elapsed, 4),
            "python_cpu_s": round(time.process_time() - cpu_start, 4),
            "ioreg_calls": calls[0],
            "psutil_available": mon.psutil is not None,
            **mon.diagnostics(),
        }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seconds", type=float, default=5)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    if not math.isfinite(args.seconds) or not 1 <= args.seconds <= 60:
        ap.error("seconds musí byť medzi 1 a 60")
    result = {
        "note": "Bez modelu a powermetrics. CPU čas je len Python proces, bez ioreg/powermetrics. "
        "Poradie je pevné; výsledok je diagnostika zberača, nie dôkaz spomalenia modelu.",
        "profiles": [
            profile(args.seconds, 0.2),
            profile(args.seconds, 1),
            profile(args.seconds, 1, False),
        ],
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
