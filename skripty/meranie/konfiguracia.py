"""Výber konfiguračného súboru podľa operačného systému."""

import os
import sys

from meranie.pomocne import ROOT


def default_config_path():
    """Mac má vlastnú konfiguráciu, všade inde sa použije tá pre Linux."""
    if sys.platform == "darwin":
        name = "frameworks_mac.json"
    else:
        name = "frameworks_linux.json"
    return os.path.join(ROOT, "config", name)
