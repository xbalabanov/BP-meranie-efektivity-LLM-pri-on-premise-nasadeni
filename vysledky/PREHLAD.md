# Prehľad sérií meraní

Surové dáta v `vysledky/` sa nemenia; analýza každej série je v `analyza_out/<séria>/`.

Modely sú vo formáte GGUF Q4_K_M. vLLM používa iné váhy, formát je uvedený v tabuľke.
PC = server `csi-compute-1`, RTX 4090 (GPU 0). Každá séria má 200 otázok a 3 opakovania.

## PC, 17.–18. 12. 2026

Čísla sú správne odpovede z 200 (striktne). Odpovede llama.cpp aj Ollamy sa medzi
opakovaniami nemenili. Hodnoty x/y/z sú jednotlivé opakovania.

| Séria | Dataset | Model | Frameworky: správne |
|---|---|---|---|
| `seria_2026-12-18_051934_48e5d5` | FinQA | Gemma 4 E4B | llama.cpp 155, Ollama 152, vLLM BF16 160 |
| `seria_2026-12-18_062449_3a9019` | BookSQL | Gemma 4 E4B | llama.cpp 43, Ollama 41, vLLM BF16 51 |
| `seria_2026-12-17_230138_46a4be` | FinQA | Qwen3.5-9B | llama.cpp 160, Ollama 158, vLLM FP8 155 |
| `seria_2026-12-18_004307_fa3e45` | BookSQL | Qwen3.5-9B | llama.cpp 39, Ollama 40, vLLM FP8 38 |
| `seria_2026-12-18_011124_6cec8a` | FinQA | Gemma 4 26B A4B | llama.cpp 164, vLLM AWQ 161/161/161 (texty sa líšia) |
| `seria_2026-12-18_015003_70517e` | BookSQL | Gemma 4 26B A4B | llama.cpp 61, vLLM AWQ 47/51/47 |
| `seria_2026-12-18_020401_82572a` | FinQA | Qwen3.6-35B-A3B | llama.cpp 161 |
| `seria_2026-12-18_022259_ade3f2` | BookSQL | Qwen3.6-35B-A3B | llama.cpp 62 |
| `seria_2026-12-18_022952_a0108b` | FinQA | Qwen3.6-27B | llama.cpp 160 |
| `seria_2026-12-18_035157_f48430` | BookSQL | Qwen3.6-27B | llama.cpp 65 |
| `seria_2026-12-18_041005_1e76f2` | FinQA | Gemma 4 31B | llama.cpp 165 |
| `seria_2026-12-18_050313_ebfa7b` | BookSQL | Gemma 4 31B | llama.cpp 70 |

Spoločná tabuľka a štatistické testy PC: `analyza_out/porovnanie_pc_final/`.

## Mac, 26.–29. 12. 2026

MacBook Pro M5, 16 GB. MLX-LM používa iné váhy (MLX 4-bit). Odpovede všetkých frameworkov
sa medzi opakovaniami nemenili.

| Séria | Dataset | Model | Frameworky: správne |
|---|---|---|---|
| `seria_2026-12-26_234923_acb4ad` | FinQA | Gemma 4 E4B | llama.cpp 150, Ollama 150, LM Studio 150, MLX-LM 140 |
| `seria_2026-12-27_052741_ef6001` | BookSQL | Gemma 4 E4B | llama.cpp 43, Ollama 43, LM Studio 43, MLX-LM 71 |
| `seria_2026-12-28_022217_c0a7b1` | FinQA | Qwen3.5-9B | llama.cpp 155, Ollama 155, LM Studio 155, MLX-LM 140 |
| `seria_2026-12-29_024937_1cb21a` | BookSQL | Qwen3.5-9B | llama.cpp 36, Ollama 36, LM Studio 36, MLX-LM 37 |

Grafy zo všetkých sérií a ich hodnoty: `analyza_out/grafy/`.

## Doplnkové meranie, 30. 12. 2026

`seria_2026-12-30_084023_2d40ef`: príkon CPU a GPU pri Ollame a llama.cpp na MacBooku, Gemma 4 E4B,
50 otázok BookSQL, 2 opakovania. Nepatrí do hlavných výsledkov. Výpis z powermetrics:
`analyza_out/seria_2026-12-30_084023_2d40ef/prikon_powermetrics.txt`.
