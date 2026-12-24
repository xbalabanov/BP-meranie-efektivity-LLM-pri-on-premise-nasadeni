# Prehľad sérií meraní

Ktorá séria je finálna, ktorá pilot a ktorá diagnostika. Surové dáta v `vysledky/` sa nemenia;
analýza každej série je v `analyza_out/<séria>/`. Stav k 18. 12. 2026.

Model, ak nie je uvedený inak: Gemma 4 E4B (GGUF Q4_K_M; MLX-LM `mlx-community/gemma-4-e4b-it-4bit`,
vLLM BF16 `google/gemma-4-E4B-it`). Mac = MacBook Pro M5 16 GB, PC = RTX 4090 (GPU 0) na `csi-compute-1`.

## Finálne – použiť v práci

### PC, finálna sada 17.–18. 12. 2026 (200 otázok, `--reps 3`, jeden kód, jedna noc 23:01–07:01)

Správne odpovede (striktne) v opakovaniach r1 / r2 / r3; llama.cpp a Ollama sú vo všetkých opakovaniach zhodné byte po byte.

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

### Staršie finálne série

| Séria | Platforma | Dataset | Obsah | Poznámka |
|---|---|---|---|---|
| `seria_2026-12-13_193035_f58b42` | PC | FinQA 200 | llama.cpp, Ollama, vLLM × 2 opak. | 155 / 152 / 160 správnych; r1 = r2; 18. 12. zopakované s rovnakým výsledkom (`48e5d5`) |
| `seria_2026-12-13_190632_3515da` | PC | BookSQL 200 | llama.cpp, Ollama, vLLM × 2 opak. | 43 / 41 / 51 správnych; r1 = r2; 18. 12. zopakované s rovnakým výsledkom (`3a9019`) |
| `seria_2026-11-10_005425_2ffc40` | Mac | FinQA 100 | llama.cpp, Ollama, LM Studio, MLX-LM × 3 opak. | porovnanie frameworkov na 100 otázkach; LM Studio ešte s predvoleným repeat penalty 1.1 |

PC série z 12. 12. (`155336_c3327f` FinQA, `164457_d2d7cb` BookSQL) majú rovnaký kód aj odpovede ako finálne;
`analyza.py` ich spáruje ako ďalšie opakovanie, ak sa analyzujú spolu.

## Platné, ale nahradiť novým behom s `--reps 2`

Mac porovnanie 2 modely × 4 frameworky × 2 datasety na 200 otázkach (1 opakovanie, súhrn a grafy
v `analyza_out/porovnanie_mac_200/`). Presnosť je deterministická a platná; po upratovaní kódu
sa zmeria znova s 2 opakovaniami. LM Studio behy z 11. 12. bežali s repeat penalty 1.1 → odpovede
sa líšia od llama.cpp, nepoužívať ich ako „rovnaký GGUF“.

| Séria | Model | Dataset | Frameworky |
|---|---|---|---|
| `seria_2026-12-10_234058_ea5acd` | Gemma | FinQA 200 | llama.cpp, MLX-LM |
| `seria_2026-12-11_004202_c662d4` | Qwen3.5-9B | FinQA 200 | llama.cpp, MLX-LM |
| `seria_2026-12-11_023209_2a5774` | Gemma | BookSQL 200 | llama.cpp, MLX-LM |
| `seria_2026-12-11_024906_bfef59` | Qwen3.5-9B | BookSQL 200 | llama.cpp, MLX-LM |
| `seria_2026-12-11_062153_51f1da` | Gemma | FinQA 200 | Ollama, LM Studio (rp 1.1) |
| `seria_2026-12-11_071701_803298` | Qwen3.5-9B | FinQA 200 | Ollama, LM Studio (rp 1.1) |
| `seria_2026-12-11_091302_eba488` | Gemma | BookSQL 200 | Ollama, LM Studio (rp 1.1) |
| `seria_2026-12-11_093048_7528d0` | Qwen3.5-9B | BookSQL 200 | Ollama, LM Studio (rp 1.1) |

## Diagnostika – len na vysvetlenie rozdielov, nie na výkon

| Séria | Platforma | Čo overuje | Výsledok |
|---|---|---|---|
| `seria_2026-12-12_133033_ed433a` | Mac | LM Studio s repeat_penalty 1.0, Qwen BookSQL 200 | zhoda s llama.cpp 199/200 → príčinou bol repeat penalty |
| `seria_2026-12-12_134548_1596dc` | Mac | LM Studio s repeat_penalty 1.0, Gemma FinQA 200 | zhoda s llama.cpp 196/200 |
| `seria_2026-12-13_085822_f73103` | PC | llama.cpp s parametrami Ollamy (`config/diagnostika/frameworks_linux_diag.json`), FinQA 50 × 2 | zhoda s Ollamou 9 → 23 z 50; zvyšok = iný build llama.cpp v Ollame |

Časy a energia diagnostických behov LM Studia neplatia (Mac sa popri nich používal).

## Piloty a staršie benchmarky

| Séria | Platforma | Obsah | Stav |
|---|---|---|---|
| `2026-10-15_194018_m5_ollama_…_r1` | Mac | prvý beh nového formátu, Ollama, 10 otázok | completed; audit v `docs/archiv/AUDIT_pilot_2026-10-15.md` |
| `seria_2026-11-07_155450_333227` | Mac | réžia monitoringu A–B–B–A (aj s energiou) + pilot frameworkov, 10 otázok | prerušená (sudo bez terminálu), réžia základného monitoringu ~2 % |
| `seria_2026-11-27_125336_9dc14c` | PC | Ollama 0.40.2, FinQA 100 × 3 (vzorka ako `2ffc40`) | completed; prvý PC benchmark, nahradený sériami z 12.–13. 12. |

## Rýchle kontroly (`--mode quick`, 2 otázky)

Overujú len spustenie, zápis, senzory a vypnutý reasoning; presnosť ani výkon z nich neplatia.

| Séria | Platforma | Obsah |
|---|---|---|
| `seria_2026-11-09_235049_8286c9` | Mac | llama.cpp, Ollama |
| `seria_2026-11-10_001426_8a965f` | Mac | 4 frameworky; LM Studio ešte s reasoningom |
| `seria_2026-11-10_004040_68ea56` | Mac | 4 frameworky, reasoning 0 – pred benchmarkom `2ffc40` |
| `seria_2026-11-26_222422_56c386` | PC | Ollama |
| `seria_2026-11-27_125213_8a98e2` | PC | Ollama |
| `seria_2026-11-27_125025_159dd7` | Mac | BookSQL, Ollama |
| `seria_2026-12-09_135305_5667c3` | Mac | 4 frameworky, nové meranie pamäte |
| `seria_2026-12-10_190146_ff7ba2`, `…_203513_ccb4c9` | Mac | BookSQL, 4 frameworky |
| `seria_2026-12-10_232851_7369ba` | Mac | Qwen3.5-9B, llama.cpp + MLX-LM |
| `seria_2026-12-11_061936_aecbc4` | Mac | Qwen3.5-9B, Ollama + LM Studio |
| `seria_2026-12-12_154857_f97c40` | PC | llama.cpp, Ollama, vLLM |
| `seria_2026-12-13_231615_d8b13d` | Mac | 4 frameworky × 2 opak. po upratovaní kódu; odpovede zhodné s 9. 12., LM Studio = llama.cpp |
| `seria_2026-12-13_232415_53768e` | PC | llama.cpp, Ollama, vLLM × 2 opak. po upratovaní; odpovede zhodné s 12. 12. |
| `seria_2026-12-14_144318_272615` | PC | Qwen3.5-9B: llama.cpp, Ollama, vLLM FP8 × 2 opak.; prvé stiahnutie modelov |
| `seria_2026-12-14_145028_71e2d3` | PC | Gemma 4 26B A4B: llama.cpp, vLLM AWQ × 2 opak.; vLLM r1 ≠ r2 v texte odpovedí |
| `seria_2026-12-14_145850_f80194` | PC | Gemma 4 31B: llama.cpp × 2 opak. |
| `seria_2026-12-14_150241_02a701` | PC | Qwen3.6-27B: llama.cpp × 2 opak. |
| `seria_2026-12-14_150640_6947fa` | PC | Qwen3.6-35B-A3B: llama.cpp × 2 opak.; celý model na GPU (196 tok/s) |

## Neúspešné alebo prerušené – nepoužívať

| Séria | Dôvod |
|---|---|
| `2026-10-15_193305_m5_ollama_…_r1` | HTTP 404 pred prvou otázkou |
| `seria_2026-11-09_235035_0f349e` | zlyhala pred prvým behom |
| `seria_2026-11-10_000131_84efd8` | LM Studio nenačítal model (cesta namiesto modelKey) |
| `seria_2026-11-10_004838_8d0309` | prerušená po 22 otázkach llama.cpp; nemiešať s `2ffc40` |
| `seria_2026-11-26_222305_bf8ad0` | prerušená (PC, Ollama) |
| `seria_2026-12-09_134643_1bddca` | MLX-LM zlyhal (pokazený `.venv` po presune projektu) |
| `seria_2026-12-17_230037_6a9644`, `…_230054_d7950c`, `…_230102_591999` | PC, falošné štarty pred finálnou sadou (prerušené ručne, 0–1 beh) |

## Súbory priamo v `analyza_out/`

`suhrn.*`, `audit_odpovedi.csv`, `opakovania.csv`, `kategorie.csv`, `historicke_piloty.csv` a
`monitor_profile.json` sú zo 7. 11. 2026 (analýza všetkých vtedajších behov naraz) – historické.
Aktuálne výstupy sú v podpriečinkoch podľa sérií a v `porovnanie_mac_200/`.
