"""Predvolená konfigurácia frameworkov (--init) a výber konfiguračného súboru podľa OS."""

import os
import sys

from meranie.pomocne import ROOT

# ======================================================================
# Predvolená konfigurácia (pomocou --init sa zapíše do --config)
# ======================================================================
GGUF = "unsloth/gemma-4-E4B-it-GGUF:Q4_K_M"  # OVERIŤ názov na huggingface.co

DEFAULT_CONFIG = {
    "_poznamka": "Pre férové porovnanie použi vo všetkých GGUF frameworkoch ten istý súbor. "
    "enabled=false framework preskočí. Ak start_cmd chýba, skript počká, "
    "kým server spustíš ručne. extra_body sa pridá do každej požiadavky. "
    "platform=null -> zistí sa automaticky (napr. m5, rtx4090). "
    "model_slug a quant tvoria názov priečinka behu; model_file je voliteľná "
    "cesta ku GGUF (llama.cpp ju inak zistí cez /props).",
    "platform": None,
    "context": 16384,
    "frameworks": [
        {
            "name": "llama.cpp",
            "enabled": True,
            "api": "openai",
            "backend": "Metal",
            "base_url": "http://localhost:8080/v1",
            "model": GGUF,
            "model_slug": "gemma4-e4b",
            "quant": "Q4_K_M",
            "start_cmd": f"llama-server -hf {GGUF} -c 16384 --jinja --reasoning off --port 8080 -ngl 99",
            "stop_cmd": None,
            "version_cmd": "llama-server --version",
            "process_names": ["llama-server"],
            "extra_body": {},
        },
        {
            "name": "ollama",
            "enabled": True,
            "api": "ollama",
            "backend": "Metal",
            "base_url": "http://localhost:11434",
            "model": f"hf.co/{GGUF}",
            "model_slug": "gemma4-e4b",
            "quant": "Q4_K_M",
            "start_cmd": None,
            "stop_cmd": f"ollama stop hf.co/{GGUF}",
            "version_cmd": "ollama --version",
            "process_names": ["ollama"],
            "extra_body": {},
        },
        {
            "name": "lmstudio",
            "enabled": False,
            "api": "openai",
            "backend": "Metal",
            "base_url": "http://localhost:1234/v1",
            "model": "bp-gemma4-e4b",
            "model_slug": "gemma4-e4b",
            "quant": "Q4_K_M",
            "start_mode": "oneshot",
            "start_cmd": "lms load gemma-4-e4b-it --identifier bp-gemma4-e4b --context-length 16384 --gpu max --parallel 1 -y && lms server start --port 1234",
            "stop_cmd": "lms server stop",
            "version_cmd": "lms version",
            "process_names": ["LM Studio", "lms"],
            "extra_body": {"reasoning_effort": "none", "repeat_penalty": 1.0},
        },
        {
            "name": "mlx-lm",
            "enabled": False,
            "api": "openai",
            "backend": "MLX",
            "base_url": "http://localhost:8081/v1",
            "model": "mlx-community/gemma-4-e4b-it-4bit",
            "model_slug": "gemma4-e4b",
            "quant": "mlx-4bit",
            "start_cmd": ".venv/bin/mlx_lm.server --model mlx-community/gemma-4-e4b-it-4bit --port 8081",
            "stop_cmd": None,
            "version_cmd": '.venv/bin/python -c "import mlx_lm; print(mlx_lm.__version__)"',
            "process_names": ["mlx_lm.server"],
            "extra_body": {"chat_template_kwargs": {"enable_thinking": False}},
        },
    ],
}


def default_config_path():
    name = (
        "frameworks_mac.json" if sys.platform == "darwin" else "frameworks_linux.json"
    )
    return os.path.join(ROOT, "config", name)
