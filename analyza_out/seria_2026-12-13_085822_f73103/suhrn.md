# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-13_085822_rtx4090-gpu0_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 50 | 41 | 41 | 2.0290 | 2.0290 | 179.1499 | 4990.0000 | 7063.9000 | 514.8013 | 500.0046 |
| 2026-12-13_085957_rtx4090-gpu0_llama.cpp-np1_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 50 | 38 | 38 | 2.2797 | 2.2797 | 180.9051 | 4930.0000 | 7166.2000 | 591.7233 | 554.2510 |
| 2026-12-13_090136_rtx4090-gpu0_llama.cpp-ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 50 | 39 | 39 | 2.0520 | 2.0520 | 180.6053 | 5070.0000 | 6621.1000 | 531.1054 | 488.7233 |
| 2026-12-13_090308_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 50 | 40 | 40 | 1.8611 | 1.8611 | 178.6285 | 5068.0000 | 6886.5000 | 477.2011 | 450.9871 |
| 2026-12-13_090434_rtx4090-gpu0_llama.cpp-np1_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 50 | 38 | 38 | 2.2799 | 2.2799 | 180.9001 | 4930.0000 | 7166.2000 | 585.7947 | 536.7677 |
| 2026-12-13_090613_rtx4090-gpu0_llama.cpp-ollama_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 50 | 39 | 39 | 2.0532 | 2.0532 | 180.5208 | 5070.0000 | 6621.0000 | 532.9627 | 497.5811 |
| 2026-12-13_090744_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 50 | 40 | 40 | 1.8624 | 1.8624 | 178.5425 | 5068.0000 | 6887.1000 | 473.7140 | 447.4263 |
| 2026-12-13_090911_rtx4090-gpu0_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 50 | 41 | 41 | 2.0296 | 2.0296 | 179.1408 | 4990.0000 | 7063.9000 | 519.8819 | 481.5969 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

