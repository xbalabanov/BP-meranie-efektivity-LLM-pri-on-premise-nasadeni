# Analýza behov FinQA

Primárne skóre: striktne rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6). Normalizované skóre povoľuje aj ×100/÷100; ide o diagnostiku, nie oficiálne FinQA execution accuracy.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Stav | Pokusy | Striktne | Normalizované | s/správnu striktne | s/správnu norm. | J/správnu striktne |
|---|---|---:|---:|---:|---:|---:|---:|
| 2026-11-07_155500_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | completed | 10 | 8 | 8 | 13.0849 | 13.0849 | — |
| 2026-11-07_155700_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | completed | 10 | 8 | 8 | 13.7657 | 13.7657 | — |
| 2026-11-07_155902_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | completed | 10 | 8 | 8 | 13.6383 | 13.6383 | — |
| 2026-11-07_160104_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | completed | 10 | 8 | 8 | 13.8397 | 13.8397 | — |
| 2026-11-07_160346_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | completed | 10 | 8 | 8 | 13.0290 | 13.0290 | — |
| 2026-11-07_162204_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | completed | 10 | 8 | 8 | 13.2160 | 13.2160 | — |
| 2026-11-07_162404_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | completed | 10 | 8 | 8 | 12.5970 | 12.5970 | 169.9632 |
| 2026-11-07_162600_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | completed | 10 | 8 | 8 | 12.7788 | 12.7788 | 177.6703 |
| 2026-11-07_162954_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | completed | 10 | 8 | 8 | 12.4878 | 12.4878 | — |
| 2026-11-07_163146_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | completed | 10 | 8 | 8 | 13.0045 | 13.0045 | 152.2772 |
| 2026-11-07_163358_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | completed | 10 | 8 | 8 | 12.8545 | 12.8545 | 172.9145 |
| 2026-11-07_163556_m5_ollama_gemma4-e4b_Q4_K_M_cot_r2 | completed | 10 | 8 | 8 | 12.9354 | 12.9354 | 181.6816 |
| 2026-11-07_163827_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2 | completed | 10 | 8 | 8 | 25.6698 | 25.6698 | — |
| 2026-11-07_174106_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r3 | aborted | 8 | 6 | 6 | 18.6886 | 18.6886 | — |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-11-07_155500_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_155700_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_155902_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_160104_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_160346_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_162204_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_162404_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_162600_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_162954_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_163146_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_163358_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_163556_m5_ollama_gemma4-e4b_Q4_K_M_cot_r2: Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_163827_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r2: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- 2026-11-07_174106_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r3: Chyby senzorov: {"powermetrics": "proces skončil pred koncom merania: 1"}; Počet uložených požiadaviek 8, plánovaných 10; ID otázok sú duplicitné alebo nesedia s plánovanou vzorkou; Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
