# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-18_020401_rtx4090-gpu0_llama.cpp_qwen3.6-35b-a3b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 200 | 161 | 164 | 2.2371 | 2.1962 | 196.1212 | 21282.0000 | 9520.5000 | 540.5938 | 520.7331 |
| 2026-12-18_021015_rtx4090-gpu0_llama.cpp_qwen3.6-35b-a3b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 200 | 161 | 164 | 2.2371 | 2.1962 | 196.0510 | 21282.0000 | 9395.0000 | 542.6567 | 497.1419 |
| 2026-12-18_021629_rtx4090-gpu0_llama.cpp_qwen3.6-35b-a3b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 200 | 161 | 164 | 2.2411 | 2.2001 | 196.1020 | 21282.0000 | 9419.8000 | 542.6225 | 501.2225 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-12-18_020401_rtx4090-gpu0_llama.cpp_qwen3.6-35b-a3b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-12-18_021015_rtx4090-gpu0_llama.cpp_qwen3.6-35b-a3b_Q4_K_M_cot_r2: Niektoré odpovede boli orezané na max_tokens
- 2026-12-18_021629_rtx4090-gpu0_llama.cpp_qwen3.6-35b-a3b_Q4_K_M_cot_r3: Niektoré odpovede boli orezané na max_tokens
