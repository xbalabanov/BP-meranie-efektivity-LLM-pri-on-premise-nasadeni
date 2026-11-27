# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | J/správnu |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| 2026-10-15_193305_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | failed | 0 | 0 | 0 | — | — | — |
| 2026-10-15_194018_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 5 | 8 | 17.5347 | 10.9592 | — |
| 2026-11-07_155500_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.0849 | 13.0849 | — |
| 2026-11-07_155700_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.7657 | 13.7657 | — |
| 2026-11-07_155902_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.6383 | 13.6383 | — |
| 2026-11-07_160104_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.8397 | 13.8397 | — |
| 2026-11-07_160346_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.0290 | 13.0290 | — |
| 2026-11-07_162204_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.2160 | 13.2160 | — |
| 2026-11-07_162404_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 12.5970 | 12.5970 | 169.9632 |
| 2026-11-07_162600_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 12.7788 | 12.7788 | 177.6703 |
| 2026-11-07_162954_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 12.4878 | 12.4878 | — |
| 2026-11-07_163146_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.0045 | 13.0045 | 152.2772 |
| 2026-11-07_163358_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 12.8545 | 12.8545 | 172.9145 |
| 2026-11-07_163556_m5_ollama_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 10 | 8 | 8 | 12.9354 | 12.9354 | 181.6816 |
| 2026-11-07_163827_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 10 | 8 | 8 | 25.6698 | 25.6698 | — |
| 2026-11-07_174106_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r3 | finqa | numeric_strict | aborted | 8 | 6 | 6 | 18.6886 | 18.6886 | — |
| 2026-11-09_235050_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.2763 | 5.2763 | — |
| 2026-11-09_235119_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.3787 | 5.3787 | — |
| 2026-11-10_000134_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.3017 | 5.3017 | 66.0284 |
| 2026-11-10_000204_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.7420 | 5.7420 | 92.1469 |
| 2026-11-10_000235_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | failed | 0 | 0 | 0 | — | — | — |
| 2026-11-10_000242_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 8.6332 | 8.6332 | 85.2614 |
| 2026-11-10_001434_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.2837 | 5.2837 | 60.2943 |
| 2026-11-10_001502_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.3884 | 5.3884 | 68.2685 |
| 2026-11-10_001533_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 8.9782 | 8.9782 | 126.6334 |
| 2026-11-10_001621_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 8.1334 | 8.1334 | 69.7502 |
| 2026-11-10_004043_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 6.4794 | 6.4794 | 97.0170 |
| 2026-11-10_004117_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.5416 | 5.5416 | 79.2700 |
| 2026-11-10_004148_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.1100 | 5.1100 | 72.9842 |
| 2026-11-10_004218_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 8.9054 | 8.9054 | 88.3527 |
| 2026-11-10_004840_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | aborted | 22 | 18 | 18 | 11.7766 | 11.7766 | 131.4236 |
| 2026-11-10_005426_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 100 | 76 | 77 | 10.9247 | 10.7828 | 123.0195 |
| 2026-11-10_010829_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 100 | 76 | 77 | 10.6987 | 10.5597 | 143.1364 |
| 2026-11-10_012214_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 100 | 77 | 78 | 11.0479 | 10.9063 | 166.3558 |
| 2026-11-10_013638_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1 | finqa | numeric_strict | completed | 100 | 77 | 79 | 13.3187 | 12.9815 | 113.5409 |
| 2026-11-10_015359_m5_ollama_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 100 | 76 | 77 | 10.6589 | 10.5205 | 145.3742 |
| 2026-11-10_020742_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 100 | 77 | 78 | 11.0339 | 10.8924 | 165.1547 |
| 2026-11-10_022204_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r2 | finqa | numeric_strict | completed | 100 | 77 | 79 | 13.2494 | 12.9139 | 113.0323 |
| 2026-11-10_023921_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 100 | 76 | 77 | 10.6699 | 10.5313 | 124.7639 |
| 2026-11-10_025304_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 100 | 77 | 78 | 10.9898 | 10.8489 | 164.9423 |
| 2026-11-10_030722_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r3 | finqa | numeric_strict | completed | 100 | 77 | 79 | 13.2578 | 12.9222 | 112.8802 |
| 2026-11-10_032439_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 100 | 76 | 77 | 10.6621 | 10.5236 | 124.8326 |
| 2026-11-10_033822_m5_ollama_gemma4-e4b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 100 | 76 | 77 | 10.6439 | 10.5057 | 145.9998 |
| 2026-11-26_222305_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | aborted | 0 | 0 | 0 | — | — | — |
| 2026-11-26_222423_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 1.1436 | 1.1436 | 300.2345 |
| 2026-11-27_125213_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 1.1688 | 1.1688 | 304.6972 |
| 2026-11-27_125336_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 100 | 76 | 77 | 2.0544 | 2.0277 | 552.0634 |
| 2026-11-27_125620_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 100 | 76 | 77 | 2.0451 | 2.0186 | 556.4967 |
| 2026-11-27_125903_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 100 | 76 | 77 | 2.0529 | 2.0263 | 557.7222 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-10-15_193305_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Pôvodný prompt neurčuje desatinnú mierku percent; striktne skóre môže penalizovať správne percentá; Počet uložených požiadaviek 0, plánovaných 10; ID otázok sú duplicitné alebo nesedia s plánovanou vzorkou; Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom
- 2026-10-15_194018_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Pôvodný prompt neurčuje desatinnú mierku percent; striktne skóre môže penalizovať správne percentá; Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom
- 2026-11-07_155500_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_155700_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_155902_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_160104_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_160346_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_162204_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_162404_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_162600_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_162954_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_163146_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_163358_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_163556_m5_ollama_gemma4-e4b_Q4_K_M_cot_r2: Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_163827_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_174106_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r3: Chyby senzorov: {"powermetrics": "proces skončil pred koncom merania: 1"}; Počet uložených požiadaviek 8, plánovaných 10; ID otázok sú duplicitné alebo nesedia s plánovanou vzorkou; Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-09_235050_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom
- 2026-11-09_235119_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom
- 2026-11-10_000235_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1: Počet uložených požiadaviek 0, plánovaných 2; ID otázok sú duplicitné alebo nesedia s plánovanou vzorkou; Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom
- 2026-11-10_001533_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1: Zaznamenané reasoning napriek thinking=false
- 2026-11-10_004840_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1: Chyby senzorov: {"powermetrics": "proces skončil pred koncom merania: 0"}; Počet uložených požiadaviek 22, plánovaných 100; ID otázok sú duplicitné alebo nesedia s plánovanou vzorkou
- 2026-11-10_013638_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-11-10_022204_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r2: Niektoré odpovede boli orezané na max_tokens
- 2026-11-10_030722_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r3: Niektoré odpovede boli orezané na max_tokens
- 2026-11-26_222305_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r1: Počet uložených požiadaviek 0, plánovaných 2; ID otázok sú duplicitné alebo nesedia s plánovanou vzorkou; Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom
