# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť servera a energia. Pamäť servera: Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru; NVIDIA = RSS + VRAM procesov servera z NVML (inak RSS + VRAM karty nad idle). Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť servera MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-14_191256_rtx4090-gpu0_llama.cpp_qwen3.5-9b_Q4_K_M_sql_r1 | booksql | local_execution | completed | 200 | 39 | 39 | 2.9638 | 2.9638 | 137.3254 | 8774.9000 | 923.4402 | 896.4294 |
| 2026-12-14_191519_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_sql_r1 | booksql | local_execution | completed | 200 | 40 | 40 | 3.1112 | 3.1112 | 133.3934 | 8836.2000 | 946.1257 | 920.8082 |
| 2026-12-14_191749_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_sql_r1 | booksql | local_execution | completed | 200 | 38 | 38 | 5.3815 | 5.3815 | 71.7399 | 25517.8000 | 1384.4547 | 1335.8008 |
| 2026-12-14_192217_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_sql_r2 | booksql | local_execution | completed | 200 | 40 | 40 | 3.1209 | 3.1209 | 132.8966 | 8836.6000 | 956.2278 | 934.2311 |
| 2026-12-14_192448_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_sql_r2 | booksql | local_execution | completed | 200 | 38 | 38 | 5.3829 | 5.3829 | 71.7299 | 25523.3000 | 1385.3754 | 1333.5595 |
| 2026-12-14_192916_rtx4090-gpu0_llama.cpp_qwen3.5-9b_Q4_K_M_sql_r2 | booksql | local_execution | completed | 200 | 39 | 39 | 2.9630 | 2.9630 | 137.3070 | 8775.0000 | 931.2101 | 907.9232 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

