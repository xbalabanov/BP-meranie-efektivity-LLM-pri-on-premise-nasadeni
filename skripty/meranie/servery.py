"""Správa serverov frameworkov: štart, čakanie na zdravie, zastavenie a overené uvoľnenie modelu.

Krok 3e – presunúť z compare_frameworks.py (stav commitu c702888):
    health_url            r. 297–299
    is_up                 r. 302–307
    wait_until_up         r. 310–318
    CleanupError          r. 321–322
    port_in_use           r. 325–334
    wait_for_release      r. 337–342
    stop_process_group    r. 345–381
    control_command       r. 384–395
    loaded_models         r. 398–413
    unload_service_models r. 416–432
    prepare_frameworks    r. 435–444
    start_server          r. 447–486
    stop_server           r. 489–500
Testy: patch.object(runner, 'port_in_use'/'control_command'/'is_up'/...) treba zmeniť na servery.
"""
import json
import os
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request

from meranie.pomocne import ROOT, http_json
