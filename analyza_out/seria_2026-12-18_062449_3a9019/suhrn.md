# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-18_062504_rtx4090-gpu0_llama.cpp_gemma4-e4b_Q4_K_M_sql_r1 | booksql | local_execution | completed | 200 | 43 | 43 | 2.3387 | 2.3387 | 180.9479 | 4990.0000 | 3211.0000 | 592.8192 | 574.0011 |
| 2026-12-18_062819_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_sql_r1 | booksql | local_execution | completed | 200 | 41 | 41 | 2.4797 | 2.4797 | 180.0535 | 5076.0000 | 3502.2000 | 622.7111 | 605.9541 |
| 2026-12-18_063125_rtx4090-gpu0_vllm_gemma4-e4b_BF16_sql_r1 | booksql | local_execution | completed | 200 | 51 | 51 | 4.1402 | 4.1402 | 89.4284 | 20134.0000 | 6153.8000 | 1138.7515 | 1114.6320 |
| 2026-12-18_063716_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_sql_r2 | booksql | local_execution | completed | 200 | 41 | 41 | 2.4781 | 2.4781 | 180.0364 | 5076.0000 | 3505.1000 | 618.3269 | 600.6488 |
| 2026-12-18_064022_rtx4090-gpu0_vllm_gemma4-e4b_BF16_sql_r2 | booksql | local_execution | completed | 200 | 51 | 51 | 4.1401 | 4.1401 | 89.4270 | 20134.0000 | 6174.4000 | 1145.3732 | 1118.8859 |
| 2026-12-18_064612_rtx4090-gpu0_llama.cpp_gemma4-e4b_Q4_K_M_sql_r2 | booksql | local_execution | completed | 200 | 43 | 43 | 2.3368 | 2.3368 | 181.0740 | 4990.0000 | 3211.0000 | 590.9050 | 577.4630 |
| 2026-12-18_064927_rtx4090-gpu0_vllm_gemma4-e4b_BF16_sql_r3 | booksql | local_execution | completed | 200 | 51 | 51 | 4.1405 | 4.1405 | 89.4211 | 20134.0000 | 6182.1000 | 1138.7083 | 1105.1295 |
| 2026-12-18_065515_rtx4090-gpu0_llama.cpp_gemma4-e4b_Q4_K_M_sql_r3 | booksql | local_execution | completed | 200 | 43 | 43 | 2.3380 | 2.3380 | 181.0077 | 4990.0000 | 3211.1000 | 584.5227 | 567.0108 |
| 2026-12-18_065830_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_sql_r3 | booksql | local_execution | completed | 200 | 41 | 41 | 2.4766 | 2.4766 | 180.0990 | 5076.0000 | 3505.3000 | 623.5954 | 608.6390 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

