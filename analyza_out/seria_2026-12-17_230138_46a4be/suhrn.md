# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-17_230139_rtx4090-gpu0_llama.cpp_qwen3.5-9b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 200 | 160 | 162 | 3.0856 | 3.0475 | 138.1189 | 7270.0000 | 9453.3000 | 950.5270 | 931.1109 |
| 2026-12-17_231006_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 200 | 158 | 159 | 3.2532 | 3.2327 | 134.6321 | 7260.0000 | 9796.0000 | 972.7697 | 923.8899 |
| 2026-12-17_231853_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_cot_r1 | finqa | numeric_strict | completed | 200 | 155 | 158 | 6.0840 | 5.9685 | 71.6480 | 20398.0000 | 5454.9000 | 1565.0834 | 1513.7120 |
| 2026-12-17_233525_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 200 | 158 | 159 | 3.2396 | 3.2192 | 135.2073 | 7260.0000 | 9796.9000 | 971.2217 | 918.9286 |
| 2026-12-17_234410_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_cot_r2 | finqa | numeric_strict | completed | 200 | 155 | 158 | 6.0845 | 5.9690 | 71.6417 | 20398.0000 | 5454.6000 | 1570.0911 | 1510.3922 |
| 2026-12-18_000042_rtx4090-gpu0_llama.cpp_qwen3.5-9b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 200 | 160 | 162 | 3.0885 | 3.0504 | 138.0182 | 7270.0000 | 9476.0000 | 955.3335 | 930.2955 |
| 2026-12-18_000909_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_cot_r3 | finqa | numeric_strict | completed | 200 | 155 | 158 | 6.0845 | 5.9689 | 71.6423 | 20398.0000 | 5468.4000 | 1570.8253 | 1513.2672 |
| 2026-12-18_002541_rtx4090-gpu0_llama.cpp_qwen3.5-9b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 200 | 160 | 162 | 3.0888 | 3.0506 | 138.0024 | 7270.0000 | 9453.3000 | 958.2744 | 929.7456 |
| 2026-12-18_003408_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_cot_r3 | finqa | numeric_strict | completed | 200 | 158 | 159 | 3.2324 | 3.2121 | 135.5390 | 7260.0000 | 9796.4000 | 968.2535 | 909.0520 |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-12-17_231006_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-12-17_231853_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-12-17_233525_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_cot_r2: Niektoré odpovede boli orezané na max_tokens
- 2026-12-17_234410_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_cot_r2: Niektoré odpovede boli orezané na max_tokens
- 2026-12-18_000909_rtx4090-gpu0_vllm_qwen3.5-9b_FP8_cot_r3: Niektoré odpovede boli orezané na max_tokens
- 2026-12-18_003408_rtx4090-gpu0_ollama_qwen3.5-9b_Q4_K_M_cot_r3: Niektoré odpovede boli orezané na max_tokens
