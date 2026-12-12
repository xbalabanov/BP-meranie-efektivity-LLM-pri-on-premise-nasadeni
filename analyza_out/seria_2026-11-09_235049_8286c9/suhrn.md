# Analýza behov FinQA

Primárne skóre: striktne rovnaká číselná mierka, tolerancia 1 % (pri nule 1e-6). Normalizované skóre povoľuje aj ×100/÷100; ide o diagnostiku, nie oficiálne FinQA execution accuracy.

Menovateľ presnosti = všetky uložené pokusy vrátane chýb. Neúplné behy sú označené a neagregujú sa. Čas a energia patria meraným požiadavkám vrátane neúspešných; štart a warm-up sú mimo. Pri súbežnosti sa používa časové okno od začiatku prvej po koniec poslednej požiadavky.

Energia je lichobežníkový odhad bez extrapolácie a bez preklenutia medzery >3 intervaly. Chýbajúce meranie nie je nula. Powermetrics a NVML majú rozdielny rozsah merania; powermetrics poskytuje priemer za interval a jeho čas tu označuje prijatie vzorky. Pamäť je maximum zachytených vzoriek počas požiadaviek; riedky monitoring môže minúť špičky.

Tok/s = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), len s tokenmi zo servera; počty streamovaných správ nie sú tokeny. Je to klientsky odhad, nie čistá rýchlosť enginu.

| Beh | Stav | Pokusy | Striktne | Normalizované | s/správnu striktne | s/správnu norm. | J/správnu striktne |
|---|---|---:|---:|---:|---:|---:|---:|
| 2026-11-09_235050_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1 | completed | 2 | 2 | 2 | 5.2763 | 5.2763 | — |
| 2026-11-09_235119_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1 | completed | 2 | 2 | 2 | 5.3787 | 5.3787 | — |

Opakovania: priemer a výberová smerodajná odchýlka časov; presnosť z prvého behu. Skupiny zhodujú model/hash, platformu, framework/verziu, nastavenia, dataset aj verziu skriptu. Rozdielne odpovede a počet dostupných hodnôt sú v opakovania.csv.

- 2026-11-09_235050_m5_llama.cpp_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom
- 2026-11-09_235119_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom
