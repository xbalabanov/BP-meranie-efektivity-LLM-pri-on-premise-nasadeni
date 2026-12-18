# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-18_051935_rtx4090-gpu0_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 200 | 155 | 158 | 2.0318 | 1.9932 | 178.7844 | 4990.0000 | 11496.9000 | 527.1530 | 510.9427 |
| 2026-12-18_052503_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 200 | 152 | 155 | 2.0057 | 1.9669 | 178.3760 | 5076.0000 | 11478.9000 | 520.3384 | 478.8373 |
| 2026-12-18_053024_rtx4090-gpu0_vllm_gemma4-e4b_BF16_cot_r1 | finqa | numeric_strict | completed | 200 | 160 | 163 | 3.7475 | 3.6785 | 89.2628 | 20396.0000 | 6183.1000 | 1052.8335 | 1022.8917 |
| 2026-12-18_054118_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 200 | 152 | 155 | 2.0058 | 1.9670 | 178.3253 | 5076.0000 | 11747.2000 | 518.7854 | 497.5241 |
| 2026-12-18_054635_rtx4090-gpu0_vllm_gemma4-e4b_BF16_cot_r2 | finqa | numeric_strict | completed | 200 | 160 | 163 | 3.7472 | 3.6782 | 89.2680 | 20396.0000 | 6175.4000 | 1049.3021 | 1022.2223 |
| 2026-12-18_055728_rtx4090-gpu0_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 200 | 155 | 158 | 2.0319 | 1.9934 | 178.7589 | 4990.0000 | 11498.2000 | 527.3707 | 508.5276 |
| 2026-12-18_060256_rtx4090-gpu0_vllm_gemma4-e4b_BF16_cot_r3 | finqa | numeric_strict | completed | 200 | 160 | 163 | 3.7473 | 3.6783 | 89.2669 | 20396.0000 | 6158.9000 | 1051.6724 | 1016.7275 |
| 2026-12-18_061348_rtx4090-gpu0_llama.cpp_gemma4-e4b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 200 | 155 | 158 | 2.0313 | 1.9927 | 178.8019 | 4990.0000 | 11487.5000 | 526.8777 | 506.9383 |
| 2026-12-18_061915_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 200 | 152 | 155 | 2.0066 | 1.9677 | 178.3420 | 5076.0000 | 11759.6000 | 516.7387 | 480.2051 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

