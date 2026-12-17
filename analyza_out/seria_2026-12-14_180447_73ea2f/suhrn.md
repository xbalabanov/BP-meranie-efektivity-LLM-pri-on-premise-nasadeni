# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť servera a energia. Pamäť servera: Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru; NVIDIA = RSS + VRAM procesov servera z NVML (inak RSS + VRAM karty nad idle). Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť servera MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-14_180448_rtx4090-gpu0_llama.cpp_qwen3.5-9b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 200 | 160 | 162 | 3.0922 | 3.0540 | 138.0563 | 16723.3000 | 956.2948 | 930.0311 |
| 2026-12-14_181316_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 200 | 158 | 159 | 3.2273 | 3.2070 | 135.8727 | 17083.0000 | 973.0990 | 944.8116 |
| 2026-12-14_182159_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_cot_r1 | finqa | numeric_strict | completed | 200 | 155 | 158 | 6.0843 | 5.9688 | 71.6444 | 25849.0000 | 1578.5259 | 1526.4100 |
| 2026-12-14_183838_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 200 | 158 | 159 | 3.2502 | 3.2298 | 134.8395 | 17051.6000 | 975.5607 | 942.1438 |
| 2026-12-14_184725_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_cot_r2 | finqa | numeric_strict | completed | 200 | 155 | 158 | 6.0847 | 5.9692 | 71.6399 | 25854.2000 | 1580.0226 | 1527.4330 |
| 2026-12-14_190357_rtx4090-gpu0_llama.cpp_qwen3.5-9b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 200 | 160 | 162 | 3.0908 | 3.0526 | 137.9955 | 16723.3000 | 962.4766 | 932.4623 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-12-14_181316_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-12-14_182159_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-12-14_183838_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_cot_r2: Niektoré odpovede boli orezané na max_tokens
- 2026-12-14_184725_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_cot_r2: Niektoré odpovede boli orezané na max_tokens
