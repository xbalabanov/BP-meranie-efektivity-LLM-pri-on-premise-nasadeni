# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-11-10_001434_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.2837 | 5.2837 | 35.3873 | 5290.5000 | — | 60.2943 | — |
| 2026-11-10_001502_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 5.3884 | 5.3884 | 35.8550 | 5712.6000 | — | 68.2685 | — |
| 2026-11-10_001533_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 8.9782 | 8.9782 | 35.8828 | 4871.4000 | — | 126.6334 | — |
| 2026-11-10_001621_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1 | finqa | numeric_strict | completed | 2 | 2 | 2 | 8.1334 | 8.1334 | 40.0694 | 4295.3000 | — | 69.7502 | — |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-11-10_001434_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_001502_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_001533_m5_lmstudio_gemma4-e4b_Q4_K_M_cot_r1: Zaznamenané reasoning napriek thinking=false; Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-10_001621_m5_mlx-lm_gemma4-e4b_mlx-4bit_cot_r1: Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
