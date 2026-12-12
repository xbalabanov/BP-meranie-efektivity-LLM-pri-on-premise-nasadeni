# Analýza behov FinQA

Primárne skóre: striktne rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6). Normalizované skóre povoľuje aj ×100/÷100; ide o diagnostiku, nie oficiálne FinQA execution accuracy.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Stav | Pokusy | Striktne | Normalizované | s/správnu striktne | s/správnu norm. | J/správnu striktne |
|---|---|---:|---:|---:|---:|---:|---:|
| 2026-11-10_005426_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | completed | 100 | 76 | 77 | 10.9247 | 10.7828 | 123.0195 |
| 2026-11-10_010829_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | completed | 100 | 76 | 77 | 10.6987 | 10.5597 | 143.1364 |
| 2026-11-10_012214_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1 | completed | 100 | 77 | 78 | 11.0479 | 10.9063 | 166.3558 |
| 2026-11-10_013638_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1 | completed | 100 | 77 | 79 | 13.3187 | 12.9815 | 113.5409 |
| 2026-11-10_015359_m5_ollama_gemma4-e4b_Q4_K_M_cot_r2 | completed | 100 | 76 | 77 | 10.6589 | 10.5205 | 145.3742 |
| 2026-11-10_020742_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r2 | completed | 100 | 77 | 78 | 11.0339 | 10.8924 | 165.1547 |
| 2026-11-10_022204_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r2 | completed | 100 | 77 | 79 | 13.2494 | 12.9139 | 113.0323 |
| 2026-11-10_023921_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2 | completed | 100 | 76 | 77 | 10.6699 | 10.5313 | 124.7639 |
| 2026-11-10_025304_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r3 | completed | 100 | 77 | 78 | 10.9898 | 10.8489 | 164.9423 |
| 2026-11-10_030722_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r3 | completed | 100 | 77 | 79 | 13.2578 | 12.9222 | 112.8802 |
| 2026-11-10_032439_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r3 | completed | 100 | 76 | 77 | 10.6621 | 10.5236 | 124.8326 |
| 2026-11-10_033822_m5_ollama_gemma4-e4b_Q4_K_M_cot_r3 | completed | 100 | 76 | 77 | 10.6439 | 10.5057 | 145.9998 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-11-10_013638_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1 : Niektoré odpovede boli orezané na max_tokens
- 2026-11-10_022204_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r2: Niektoré odpovede boli orezané na max_tokens
- 2026-11-10_030722_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r3: Niektoré odpovede boli orezané na max_token s
