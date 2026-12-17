# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-11-10_000134_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.3017 | 5.3017 | 35.3332 | 2874.4000 | — | 66.0284 | — |
| 2026-11-10_000204_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.7420 | 5.7420 | 31.8090 | 6543.2000 | — | 92.1469 | — |
| 2026-11-10_000235_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | failed | 0 | 0 | 0 | — | — | — | — | — | — | — |
| 2026-11-10_000242_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 8.6332 | 8.6332 | 37.6578 | 4475.6000 | — | 85.2614 | — |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-11-10_000134_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_000204_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_000235_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1: Počet uložených požiadaviek 0, plánovaných 2; ID otázok sú duplicitné alebo nesedia s plánovanou vzorkou; Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom
- 2026-11-10_000242_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
