# Analýza benchmarkov

FinQA: rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6); normalizované skóre povoľuje ×100/÷100. BookSQL: lokálna zhoda výsledkov SQL, vrátane duplicít a poradia stĺpcov; ORDER BY v referencii vyžaduje poradie riadkov. Stĺpce striktne/normalizované pre BookSQL obsahujú rovnaké execution skóre pre kompatibilitu. Nejde o oficiálne leaderboard metriky. Datasety sa vyhodnocujú oddelene.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Hlavné metriky porovnania: rýchlosť generovania (tok/s), pamäť modelu a energia. Pamäť modelu: NVIDIA = maximum VRAM procesov servera z NVML (inak VRAM karty nad idle), vrátane CUDA kontextu a KV cache; Apple (unified memory) = maximum pamäte systému nad kľudovým stavom pred štartom servera, lebo RSS ani phys_footprint nevidia váhy v GPU bufferoch namapovaných zo súboru. RAM hosta (len NVIDIA) = maximum RSS procesov servera počas požiadaviek; obsahuje aj stránky GGUF namapovaného cez mmap, preto sa s VRAM nesčítava. Mac je citlivejší na ostatné aplikácie a drift pamäte macOS počas dlhého behu, preto sa uvádza aj pamäť modelu po načítaní (maximum od načítania po koniec warm-upu, najbližšie k baseline). vLLM si VRAM alokuje vopred, jeho hodnota zodpovedá nastaveniu gpu-memory-utilization, nie potrebe modelu. Energia na NVIDIA z kumulatívneho počítadla NVML, inak integráciou výkonu. Idle = medián/priemer počas 5 s pred štartom servera (staršie behy: jedna vzorka pred štartom, len pamäť); energia nad idle = energia − idle výkon × čas požiadaviek. Mac (CPU+GPU+ANE) a NVML (len GPU) nemerajú to isté, energiu preto porovnávať v rámci platformy.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Dataset | Metrika | Stav | Pokusy | Striktne / execution | Normalizované / execution | s/správnu | s/správnu norm. | Gen. tok/s | Pamäť modelu MiB | RAM hosta MiB | J/správnu | J/správnu nad idle |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-11-07_155500_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.0849 | 13.0849 | 34.9936 | — | — | — | — |
| 2026-11-07_155700_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.7657 | 13.7657 | 33.4782 | 5711.4000 | — | — | — |
| 2026-11-07_155902_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.6383 | 13.6383 | 33.7791 | 6344.9000 | — | — | — |
| 2026-11-07_160104_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.8397 | 13.8397 | 34.1189 | — | — | — | — |
| 2026-11-07_160346_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.0290 | 13.0290 | 35.4981 | — | — | — | — |
| 2026-11-07_162204_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.2160 | 13.2160 | 34.8091 | — | — | — | — |
| 2026-11-07_162404_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 12.5970 | 12.5970 | 36.8544 | 6045.1000 | — | 169.9632 | — |
| 2026-11-07_162600_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 12.7788 | 12.7788 | 36.3597 | 6004.2000 | — | 177.6703 | — |
| 2026-11-07_162954_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 12.4878 | 12.4878 | 36.7834 | — | — | — | — |
| 2026-11-07_163146_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 13.0045 | 13.0045 | 36.4687 | 5492.8000 | — | 152.2772 | — |
| 2026-11-07_163358_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | finqa | numeric_strict | completed | 10 | 8 | 8 | 12.8545 | 12.8545 | 36.0212 | 6763.4000 | — | 172.9145 | — |
| 2026-11-07_163556_m5_ollama_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 10 | 8 | 8 | 12.9354 | 12.9354 | 35.9375 | 6249.4000 | — | 181.6816 | — |
| 2026-11-07_163827_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2 | finqa | numeric_strict | completed | 10 | 8 | 8 | 25.6698 | 25.6698 | 18.8668 | 5919.2000 | — | — | — |
| 2026-11-07_174106_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r3 | finqa | numeric_strict | aborted | 8 | 6 | 6 | 18.6886 | 18.6886 | 27.6468 | 6450.3000 | — | — | — |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-11-07_155500_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_155700_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens; Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-07_155902_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens; Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-07_160104_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_160346_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_162204_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_162404_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens; Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-07_162600_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens; Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-07_162954_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_163146_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens; Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-07_163358_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens; Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-07_163556_m5_ollama_gemma4-e4b_Q4_K_M_cot_r2: Niektoré odpovede boli orezané na max_tokens; Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-07_163827_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens; Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
- 2026-11-07_174106_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r3: Chyby senzorov: {"powermetrics": "proces skončil pred koncom merania: 1"}; Počet uložených požiadaviek 8, plánovaných 10; ID otázok sú duplicitné alebo nesedia s plánovanou vzorkou; Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens; Pamäť nad idle zo staršieho behu: baseline z jednej vzorky pred štartom, len orientačne
