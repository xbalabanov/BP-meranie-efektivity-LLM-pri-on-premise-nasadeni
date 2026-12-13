"""Metadáta behu do run.json: platforma, verzia skriptu, detaily servera a modelu.

Krok 3f – presunúť z compare_frameworks.py (stav commitu c702888):
    platform_info         r. 884–916
    platform_slug         r. 919–926
    script_version        r. 929–940   + rozšíriť hash na všetky súbory v meranie/ a datasety/
    ollama_model_blob     r. 943–960
    server_details        r. 963–987
    hf_snapshot           r. 990–1011
    model_already_loaded  r. 1014–1023
"""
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
