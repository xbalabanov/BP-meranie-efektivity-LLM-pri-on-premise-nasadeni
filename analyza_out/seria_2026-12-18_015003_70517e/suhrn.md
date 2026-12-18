# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-18_015019_rtx4090-gpu0_llama.cpp_gemma4-26b-a4b_Q4_K_M_sql_r1 | booksql | local_execution | completed | 200 | 61 | 61 | 1.5906 | 1.5906 | 174.1257 | 18088.0000 | 1837.5000 | 390.5438 | 377.4598 |
| 2026-12-18_015223_rtx4090-gpu0_vllm_gemma4-26b-a4b_AWQ-4bit_sql_r1 | booksql | local_execution | completed | 200 | 47 | 47 | 1.6424 | 1.6424 | 166.5031 | 21338.0000 | 6239.3000 | 405.9659 | 390.2859 |
| 2026-12-18_015452_rtx4090-gpu0_vllm_gemma4-26b-a4b_AWQ-4bit_sql_r2 | booksql | local_execution | completed | 200 | 51 | 51 | 1.5252 | 1.5252 | 166.5512 | 21338.0000 | 6267.8000 | 379.4051 | 369.1303 |
| 2026-12-18_015722_rtx4090-gpu0_llama.cpp_gemma4-26b-a4b_Q4_K_M_sql_r2 | booksql | local_execution | completed | 200 | 61 | 61 | 1.5927 | 1.5927 | 174.0520 | 18088.0000 | 1837.7000 | 386.1870 | 371.7630 |
| 2026-12-18_015927_rtx4090-gpu0_llama.cpp_gemma4-26b-a4b_Q4_K_M_sql_r3 | booksql | local_execution | completed | 200 | 61 | 61 | 1.5922 | 1.5922 | 174.0373 | 18088.0000 | 1837.2000 | 388.7558 | 373.6596 |
| 2026-12-18_020131_rtx4090-gpu0_vllm_gemma4-26b-a4b_AWQ-4bit_sql_r3 | booksql | local_execution | completed | 200 | 47 | 47 | 1.6569 | 1.6569 | 166.6376 | 21338.0000 | 6258.2000 | 409.1675 | 395.3209 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

