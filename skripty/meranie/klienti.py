"""Streamovací klienti (TTFT meraný na strane klienta): OpenAI-kompatibilné API a natívne Ollama API.

Krok 3c – presunúť z compare_frameworks.py (stav commitu c702888):
    _post_stream          r. 173–187
    run_openai            r. 190–240
    run_ollama            r. 243–283
    OLLAMA_TIMINGS        r. 287–288
    CLIENTS               r. 291
"""
import json
import time
import urllib.error
import urllib.request
