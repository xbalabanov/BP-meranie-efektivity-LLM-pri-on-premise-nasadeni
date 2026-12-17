# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-13_193035_rtx4090-gpu0_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 200 | 155 | 158 | 2.0303 | 1.9918 | 178.8443 | 4990.0000 | 11490.4000 | 525.3971 | 508.1346 |
| 2026-12-13_193602_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 200 | 152 | 155 | 2.0057 | 1.9669 | 178.3187 | 5076.0000 | 11794.3000 | 518.7252 | 488.0164 |
| 2026-12-13_194119_rtx4090-gpu0_vllm_gemma4-e4b_BF16_cot_r1 | finqa | numeric_strict | completed | 200 | 160 | 163 | 3.7477 | 3.6787 | 89.2592 | 20396.0000 | 6260.5000 | 1052.0398 | 1022.5460 |
| 2026-12-13_195211_rtx4090-gpu0_ollama_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 200 | 152 | 155 | 2.0046 | 1.9658 | 178.3940 | 5076.0000 | 11794.7000 | 517.5093 | 495.9458 |
| 2026-12-13_195728_rtx4090-gpu0_vllm_gemma4-e4b_BF16_cot_r2 | finqa | numeric_strict | completed | 200 | 160 | 163 | 3.7479 | 3.6789 | 89.2513 | 20396.0000 | 6225.7000 | 1051.7536 | 1016.2501 |
| 2026-12-13_200819_rtx4090-gpu0_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 200 | 155 | 158 | 2.0301 | 1.9915 | 178.8584 | 4990.0000 | 11501.1000 | 528.3228 | 498.3946 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

