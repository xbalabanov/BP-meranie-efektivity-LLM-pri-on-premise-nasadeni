# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť servera a energia. Pamäť servera = súčet procesov servera aj s potomkami: Mac phys_footprint (CPU aj GPU časť unified memory), NVIDIA RSS + VRAM procesov z NVML. vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas merania pred štartom servera; energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť servera MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-09_134647_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.3222 | 5.3222 | 35.1675 | 1771.2000 | 61.3957 | 50.0664 |
| 2026-12-09_134738_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.2950 | 5.2950 | 35.0975 | 2391.9000 | 70.9729 | 63.6473 |
| 2026-12-09_134814_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.1343 | 5.1343 | 35.1400 | 1828.8000 | 56.8649 | 52.2497 |
| 2026-12-09_134855_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1 | finqa | numeric_strict | failed | 0 | 0 | 0 | — | — | — | — | — | — |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-12-09_134647_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1: Chyby senzorov: {"footprint": "PID 39949: [Errno 3] proc_pid_rusage"}
- 2026-12-09_134738_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Chyby senzorov: {"footprint": "PID 40078: [Errno 3] proc_pid_rusage"}
- 2026-12-09_134814_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1: Chyby senzorov: {"footprint": "PID 40189: [Errno 3] proc_pid_rusage"}
- 2026-12-09_134855_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1: Počet uložených požiadaviek 0, plánovaných 2; ID otázok sú duplicitné alebo nesedia s plánovanou vzorkou; Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom
