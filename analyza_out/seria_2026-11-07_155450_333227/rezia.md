# Kontrola réžie monitoringu

A = bez senzorov; B = monitoring (blok energia na Macu zahŕňa aj powermetrics). Rozdiel = 100 × (priemer B / priemer A − 1). Dve merania na variant sú orientačné. Pri čase a TTFT je kladný rozdiel spomalenie, pri tok/s zrýchlenie.

| Blok | Metrika | A | B | Rozdiel % | Rovnaké odpovede a tokeny |
|---|---|---:|---:|---:|---|
| zaklad | cas_poziadaviek_s | 107.6987 | 109.6160 | 1.7802 | True |
| zaklad | ttft_median_s | 1.1128 | 1.1363 | 2.1141 | True |
| zaklad | generovanie_tok_s | 34.5562 | 33.6287 | -2.6841 | True |
| energia | cas_poziadaviek_s | 102.8150 | 101.5032 | -1.2759 | True |
| energia | ttft_median_s | 0.9654 | 1.1292 | 16.9589 | True |
| energia | generovanie_tok_s | 35.7963 | 36.6070 | 2.2649 | True |

- zaklad_B1: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- zaklad_B2: Energia nedostupná: chýba úplné pokrytie meraných požiadaviek výkonom; Niektoré odpovede boli orezané na max_tokens
- energia_B1: Niektoré odpovede boli orezané na max_tokens
- energia_B2: Niektoré odpovede boli orezané na max_tokens
