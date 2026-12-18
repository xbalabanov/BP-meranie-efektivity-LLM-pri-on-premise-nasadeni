# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-18_011124_rtx4090-gpu0_llama.cpp_gemma4-26b-a4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 200 | 164 | 167 | 2.2629 | 2.2223 | 170.8911 | 18090.0000 | 9941.4000 | 534.9667 | 517.3422 |
| 2026-12-18_011750_rtx4090-gpu0_vllm_gemma4-26b-a4b_AWQ-4bit_cot_r1 | finqa | numeric_strict | completed | 200 | 161 | 164 | 2.0414 | 2.0040 | 165.1975 | 21494.0000 | 6262.6000 | 516.9903 | 501.6389 |
| 2026-12-18_012417_rtx4090-gpu0_vllm_gemma4-26b-a4b_AWQ-4bit_cot_r2 | finqa | numeric_strict | completed | 200 | 161 | 164 | 2.0143 | 1.9774 | 165.2217 | 21494.0000 | 6274.6000 | 510.2101 | 493.5935 |
| 2026-12-18_013038_rtx4090-gpu0_llama.cpp_gemma4-26b-a4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 200 | 164 | 167 | 2.2616 | 2.2210 | 170.8516 | 18090.0000 | 9994.5000 | 535.2563 | 511.8485 |
| 2026-12-18_013704_rtx4090-gpu0_llama.cpp_gemma4-26b-a4b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 200 | 164 | 167 | 2.2595 | 2.2189 | 170.8622 | 18090.0000 | 10049.1000 | 534.5872 | 498.0098 |
| 2026-12-18_014329_rtx4090-gpu0_vllm_gemma4-26b-a4b_AWQ-4bit_cot_r3 | finqa | numeric_strict | completed | 200 | 161 | 164 | 1.9974 | 1.9609 | 165.2309 | 21494.0000 | 6264.7000 | 506.5923 | 492.0200 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-12-18_011750_rtx4090-gpu0_vllm_gemma4-26b-a4b_AWQ-4bit_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-12-18_012417_rtx4090-gpu0_vllm_gemma4-26b-a4b_AWQ-4bit_cot_r2: Niektoré odpovede boli orezané na max_tokens
