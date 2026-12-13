"""Monitorovanie počas behu -> monitor.csv (pamäť, výkon, vyťaženie, teplota).

Krok 3d – presunúť z compare_frameworks.py (stav commitu c702888):
    komentár k stĺpcom    r. 504–512
    MONITOR_COLS          r. 513–516
    _footprint_reader     r. 520–544
    Monitor               r. 547–805
    keep_sudo_alive       r. 1290–1293
"""
import csv
import os
import re
import subprocess
import sys
import threading
import time

from meranie.pomocne import MIB
