# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-18_004323_rtx4090-gpu0_llama.cpp_qwen3.5-9b_Q4_K_M_sql_r1 | booksql | local_execution | completed | 200 | 39 | 39 | 2.9524 | 2.9524 | 137.4337 | 7268.0000 | 1506.9000 | 923.6945 | 903.6545 |
| 2026-12-18_004545_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_sql_r1 | booksql | local_execution | completed | 200 | 40 | 40 | 3.1032 | 3.1032 | 133.4635 | 7258.0000 | 1579.6000 | 948.6587 | 930.2550 |
| 2026-12-18_004815_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_sql_r1 | booksql | local_execution | completed | 200 | 38 | 38 | 5.3811 | 5.3811 | 71.7487 | 20086.0000 | 5439.7000 | 1383.2131 | 1342.4985 |
| 2026-12-18_005243_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_sql_r2 | booksql | local_execution | completed | 200 | 40 | 40 | 3.1095 | 3.1095 | 133.2532 | 7258.0000 | 1580.4000 | 941.3689 | 912.3950 |
| 2026-12-18_005513_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_sql_r2 | booksql | local_execution | completed | 200 | 38 | 38 | 5.3818 | 5.3818 | 71.7428 | 20086.0000 | 5432.5000 | 1381.2032 | 1348.8592 |
| 2026-12-18_005941_rtx4090-gpu0_llama.cpp_qwen3.5-9b_Q4_K_M_sql_r2 | booksql | local_execution | completed | 200 | 39 | 39 | 2.9530 | 2.9530 | 137.4442 | 7268.0000 | 1506.9000 | 917.6609 | 896.1452 |
| 2026-12-18_010203_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_sql_r3 | booksql | local_execution | completed | 200 | 38 | 38 | 5.3816 | 5.3816 | 71.7429 | 20086.0000 | 5446.3000 | 1378.6832 | 1332.4788 |
| 2026-12-18_010631_rtx4090-gpu0_llama.cpp_qwen3.5-9b_Q4_K_M_sql_r3 | booksql | local_execution | completed | 200 | 39 | 39 | 2.9550 | 2.9550 | 137.4200 | 7268.0000 | 1507.0000 | 917.6134 | 897.3410 |
| 2026-12-18_010853_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_sql_r3 | booksql | local_execution | completed | 200 | 40 | 40 | 3.1087 | 3.1087 | 133.1731 | 7258.0000 | 1580.1000 | 941.7009 | 913.3029 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

