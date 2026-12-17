# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-13_231618_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.7974 | 5.7974 | 32.0890 | 4592.2000 | — | 94.7556 | 80.6560 |
| 2026-12-13_231659_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.3109 | 5.3109 | 35.2461 | 5053.9000 | — | 74.1294 | 70.6960 |
| 2026-12-13_231734_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 4.8053 | 4.8053 | 35.8283 | 4471.7000 | — | 50.5633 | 41.1385 |
| 2026-12-13_231813_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 9.1336 | 9.1336 | 35.7394 | 3528.8000 | — | 91.1801 | 67.7820 |
| 2026-12-13_231859_m5_ollama_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.4761 | 5.4761 | 34.1105 | 3894.5000 | — | 78.4899 | 67.2310 |
| 2026-12-13_231935_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 2 | 2 | 2 | 4.7793 | 4.7793 | 36.0723 | 5890.5000 | — | 54.7923 | 50.8542 |
| 2026-12-13_232008_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r2 | finqa | numeric_strict | completed | 2 | 2 | 2 | 8.5096 | 8.5096 | 38.2618 | 4253.0000 | — | 76.3176 | 70.4964 |
| 2026-12-13_232050_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.7722 | 5.7722 | 32.4923 | 5167.0000 | — | 75.1883 | 54.0604 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

