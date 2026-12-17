# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-11-10_005426_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 100 | 76 | 77 | 10.9247 | 10.7828 | 36.3135 | 4420.9000 | — | 123.0195 | — |
| 2026-11-10_010829_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 100 | 76 | 77 | 10.6987 | 10.5597 | 37.1431 | 8063.8000 | — | 143.1364 | — |
| 2026-11-10_012214_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 100 | 77 | 78 | 11.0479 | 10.9063 | 36.9481 | 7523.6000 | — | 166.3558 | — |
| 2026-11-10_013638_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1 | finqa | numeric_strict | completed | 100 | 77 | 79 | 13.3187 | 12.9815 | 40.8982 | 6986.7000 | — | 113.5409 | — |
| 2026-11-10_015359_m5_ollama_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 100 | 76 | 77 | 10.6589 | 10.5205 | 37.3213 | 6317.9000 | — | 145.3742 | — |
| 2026-11-10_020742_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 100 | 77 | 78 | 11.0339 | 10.8924 | 36.9845 | 7391.6000 | — | 165.1547 | — |
| 2026-11-10_022204_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r2 | finqa | numeric_strict | completed | 100 | 77 | 79 | 13.2494 | 12.9139 | 41.0859 | 7258.5000 | — | 113.0323 | — |
| 2026-11-10_023921_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 100 | 76 | 77 | 10.6699 | 10.5313 | 37.2410 | 6335.7000 | — | 124.7639 | — |
| 2026-11-10_025304_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 100 | 77 | 78 | 10.9898 | 10.8489 | 37.1398 | 7333.8000 | — | 164.9423 | — |
| 2026-11-10_030722_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r3 | finqa | numeric_strict | completed | 100 | 77 | 79 | 13.2578 | 12.9222 | 41.0576 | 7259.8000 | — | 112.8802 | — |
| 2026-11-10_032439_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 100 | 76 | 77 | 10.6621 | 10.5236 | 37.2719 | 6337.3000 | — | 124.8326 | — |
| 2026-11-10_033822_m5_ollama_gemma4-e4b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 100 | 76 | 77 | 10.6439 | 10.5057 | 37.3459 | 8142.9000 | — | 145.9998 | — |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-11-10_005426_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_010829_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_012214_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_013638_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1: Niektoré odpovede boli orezané na max_tokens; Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_015359_m5_ollama_gemma4-e4b_Q4_K_M_cot_r2: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_020742_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r2: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_022204_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r2: Niektoré odpovede boli orezané na max_tokens; Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_023921_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_025304_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r3: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_030722_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r3: Niektoré odpovede boli orezané na max_tokens; Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_032439_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r3: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_033822_m5_ollama_gemma4-e4b_Q4_K_M_cot_r3: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
