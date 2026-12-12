# Analýza behov FinQA

Primárne skóre: striktne rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6). Normalizované skóre povoľuje aj ×100/÷100; ide o diagnostiku, nie oficiálne FinQA execution accuracy.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Stav | Pokusy | Striktne | Normalizované | s/správnu striktne | s/správnu norm. | J/správnu striktne |
|---|---|---:|---:|---:|---:|---:|---:|
| 2026-11-10_004043_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | completed | 2 | 2 | 2 | 6.4794 | 6.4794 | 97.0170 |
| 2026-11-10_004117_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | completed | 2 | 2 | 2 | 5.5416 | 5.5416 | 79.2700 |
| 2026-11-10_004148_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1 | completed | 2 | 2 | 2 | 5.1100 | 5.1100 | 72.9842 |
| 2026-11-10_004218_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1 | completed | 2 | 2 | 2 | 8.9054 | 8.9054 | 88.3527 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

