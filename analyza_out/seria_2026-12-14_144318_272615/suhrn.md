# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-14_144319_rtx4090-gpu0_llama.cpp_qwen3.5-9b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 1.6984 | 1.6984 | 138.3084 | 7268.0000 | 1834.1000 | 485.6779 | 473.8696 |
| 2026-12-14_144438_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 2.5537 | 2.5537 | 138.4009 | 7252.0000 | 2220.7000 | 745.0036 | 726.4279 |
| 2026-12-14_144502_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 2.8624 | 2.8624 | 71.5483 | 20172.0000 | 6255.6000 | 704.5838 | 679.0765 |
| 2026-12-14_144857_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 2 | 2 | 2 | 2.6357 | 2.6357 | 134.5217 | 7252.0000 | 2051.7000 | 789.6796 | 765.4383 |
| 2026-12-14_144916_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_cot_r2 | finqa | numeric_strict | completed | 2 | 2 | 2 | 2.8529 | 2.8529 | 71.7928 | 20170.0000 | 5468.3000 | 686.8350 | 662.9922 |
| 2026-12-14_145011_rtx4090-gpu0_llama.cpp_qwen3.5-9b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 2 | 2 | 2 | 1.7136 | 1.7136 | 138.3178 | 7268.0000 | 1830.4000 | 493.7620 | 479.5713 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

