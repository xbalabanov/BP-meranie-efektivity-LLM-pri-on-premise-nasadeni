# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť servera a energia. Pamäť servera: Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru; NVIDIA = RSS + VRAM procesov servera z NVML (inak RSS + VRAM karty nad idle). Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť servera MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-14_193139_rtx4090-gpu0_llama.cpp_gemma4-26b-a4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 200 | 164 | 167 | 2.2683 | 2.2275 | 170.7101 | 28151.9000 | 537.8892 | 517.0876 |
| 2026-12-14_193807_rtx4090-gpu0_vllm_gemma4-26b-a4b_AWQ-4bit_cot_r1 | finqa | numeric_strict | completed | 200 | 159 | 162 | 2.0794 | 2.0409 | 165.1980 | 27780.5000 | 528.6919 | 514.3675 |
| 2026-12-14_194435_rtx4090-gpu0_vllm_gemma4-26b-a4b_AWQ-4bit_cot_r2 | finqa | numeric_strict | completed | 200 | 160 | 163 | 1.9653 | 1.9291 | 165.2412 | 27782.7000 | 501.8234 | 487.9691 |
| 2026-12-14_195046_rtx4090-gpu0_llama.cpp_gemma4-26b-a4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 200 | 164 | 167 | 2.2608 | 2.2202 | 170.6657 | 28045.6000 | 540.5012 | 517.8476 |
| 2026-12-14_195711_rtx4090-gpu0_llama.cpp_gemma4-26b-a4b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 200 | 164 | 167 | 2.2622 | 2.2216 | 170.5375 | 28087.3000 | 538.8491 | 499.6175 |
| 2026-12-14_200337_rtx4090-gpu0_vllm_gemma4-26b-a4b_AWQ-4bit_cot_r3 | finqa | numeric_strict | completed | 200 | 161 | 164 | 1.9960 | 1.9595 | 165.2407 | 27776.2000 | 509.3374 | 489.6730 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-12-14_193807_rtx4090-gpu0_vllm_gemma4-26b-a4b_AWQ-4bit_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-12-14_200337_rtx4090-gpu0_vllm_gemma4-26b-a4b_AWQ-4bit_cot_r3: Niektoré odpovede boli orezané na max_tokens
