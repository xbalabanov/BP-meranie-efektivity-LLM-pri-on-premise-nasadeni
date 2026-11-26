# Audit pilotu z 15. 10. 2026

Audit vykonaný 7. 11. 2026 z nemenného behu
`vysledky/2026-10-15_194018_m5_ollama_gemma4-e4b_Q4_K_M_cot_r1/`
a lokálneho `data/finqa/test.json`. Nová inferencia sa nespúšťala.

Primárne skóre podľa dohodnutej metodiky je striktná číselná zhoda s toleranciou
1 % (pre nulu absolútne 1e-6). Druhé skóre povoľuje aj mierku ×100/÷100.
Surové dáta, referenčné odpovede ani staré skóre sa nemenia.

| # | ID otázky | Odpoveď modelu | FinQA exe_ans | Striktne | Normalizované | Posúdenie |
|---|---|---:|---:|---|---|---|
| 1 | ETR/2016/page_23.pdf-2 | 94 | 94 | áno | áno | 5829 − 5735 = 94 |
| 2 | INTC/2015/page_41.pdf-4 | 14.46 | 0.14464 | nie | áno | Správne percento: 8.1 / 56 × 100; rozdiel reprezentácie |
| 3 | ADI/2011/page_61.pdf-2 | 9.86 | 0.09864 | nie | áno | Správne percento: (153.7 − 139.9) / 139.9 × 100 |
| 4 | FIS/2010/page_70.pdf-2 | 0.02895 | 0.02899 | áno | áno | 121.4 / 4187.8 ≈ 0.028989; v tolerancii |
| 5 | MAS/2017/page_27.pdf-2 | 1.1197 | 1.1197 | áno | áno | Rozdiel výnosov: (318.46 − 206.49) / 100 |
| 6 | SYY/2006/page_71.pdf-1 | 8.62 | 0.06757 | nie | nie | Nesúlad rokov v referenčnom programe, viď nižšie |
| 7 | AES/2010/page_227.pdf-3 | 29.53 | 0.10039 | nie | nie | Model zaradil viac rokov do krátkodobého dlhu; 463 / 4612 ≈ 0.10039 |
| 8 | GS/2015/page_188.pdf-2 | 11.69 | 0.11689 | nie | áno | 301 / 2575 ≈ 0.116932; percento správne v tolerancii, drobný rozdiel aj v referencii |
| 9 | MO/2016/page_19.pdf-1 | yes | yes | áno | áno | 286.61 > 198.09 |
| 10 | CMCSA/2015/page_112.pdf-2 | −35 | −35 | áno | áno | 1136 − 1171 = −35 |

Výsledok: **5/10 striktne, 8/10 normalizované**. Všetkých desať odpovedí má
jednoznačný posledný riadok `Final answer`. Nezaznamenali sa chyby API, orezanie
ani samostatný reasoning text. Nulový reasoning text sám osebe nedokazuje vnútorné
správanie modelu; ide o pozorovanie výstupu API.

Súčet klientskych časov: **87.6734 s**, medián TTFT **0.96375 s**.
Čas na správnu odpoveď: **17.53468 s striktne**, **10.959175 s normalizovane**.
Energia sa nemerala. Načítanie bolo v metadátach zaznamenané ako 5.02 s a je mimo
týchto metrík.

## Otázka 6: konkrétny nesúlad anotácie

Otázka žiada zmenu z 2. júla 2005 na 1. júla 2006. Text uvádza nájomné
100,690,000 / 92,710,000 / 86,842,000 za fiškálne roky 2006 / 2005 / 2004.
Model použil `(100690000 − 92710000) / 92710000 ≈ 0.086075`, teda približne 8.61 %.
Jeho výsledok 8.62 % je v tolerancii voči tomuto výpočtu.

Referenčný program je `subtract(92710000, 86842000), divide(#0, 86842000)`:
počíta zmenu 2004 → 2005, približne 6.757 %. Ide o doložený nesúlad medzi otázkou,
textom a programom. Benchmarkové skóre zostáva podľa pôvodného `exe_ans`.
Prípadné opravené skóre by muselo byť samostatnou, vopred zdokumentovanou analýzou.

## Interpretácia a ďalší krok

Pôvodný prompt hovoril „no % sign“, ale neurčil mierku. Tri rozdiely striktnej
presnosti sú správne percentá, preto **50 % nemožno interpretovať ako päť vecne
nesprávnych výpočtov**. Na budúce behy používateľ schválil explicitné desatinné
pomery percent. Nové prompty sú uložené v `run.json`; staré a nové prompty sa
neagregujú do jednej skupiny.

Otázka 7 má aj zvláštne bunky `2014` v riadkoch 2012/2013; základ správnej odpovede
je však splatnosť 2011 / celkový dlh a chybný záver modelu je zrejmý aj bez týchto
buniek. Originálny PDF výkaz sa v tomto audite neoveroval.

Druhý uložený októbrový beh (`193305`) skončil HTTP 404 pred prvou otázkou.
Analyzátor ho vykazuje ako zlyhaný s 0 pokusmi; nevytvára z neho 0 % presnosť.
