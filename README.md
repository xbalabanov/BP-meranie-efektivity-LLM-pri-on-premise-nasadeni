# BP – benchmark LLM frameworkov na FinQA

Testovacie skripty k bakalárskej práci *Analýza efektivity veľkých jazykových modelov pri on-premise nasadení*.
Repozitár synchronizuje testy medzi MacBookom (M5) a školským PC (RTX 5080).

BookSQL (text-to-SQL): adaptér, lokálne SQLite execution skóre a spoločný launcher
sú implementované. [Stiahnutie, validácia a spustenie](docs/BOOKSQL.md).
Reálne BookSQL dáta a modelové behy zatiaľ neboli overené.

**Stav 10. 11. 2026:** dokončený benchmark 100 otázok × 4 frameworky × 3 opakovania
za 2 h 57 min, vrátane merania energie. Aktuálne výsledky, obmedzenia a ďalší postup:
[handoff dokončeného benchmarku](docs/archiv/HANDOFF_2026-11-10_benchmark.md).

```
skripty/        spusti_merania.py (séria meraní), compare_frameworks.py (jeden beh), analyza.py, grafy.py
config/         frameworks_mac.json (Mac) a frameworks_linux.json (školský PC) – vyberie sa automaticky;
                diagnostika/ = jednorazové diagnostické konfigurácie
data/finqa/     FinQA dataset (MIT, github.com/czyssrs/FinQA) – netreba nič sťahovať
docs/           návody a metodika merania; archiv/ = staré handoffy a audit pilotu
vysledky/       série meraní: run.json, requests.jsonl, monitor.csv, server.log (jeden priečinok = jeden beh)
archiv/         finqa_test.py (starý pilotný nástroj) a stare_vysledky/ (pilot zo septembra)
```

## Postup na každom stroji

```bash
git pull
python3 skripty/compare_frameworks.py --n 10 --only ollama     # 3 opakovania, každé vlastný priečinok
git add vysledky && git commit -m "beh: <platforma> <framework>" && git push
```

Skripty používajú len štandardnú knižnicu Pythonu; voliteľne `psutil`, `pynvml` (NVIDIA), `matplotlib`.

## Analýza a kontrola merania (7. 11. 2026)

Bežné meranie (pridané 9. 11.):

```bash
python3 skripty/spusti_merania.py --mode quick
python3 skripty/spusti_merania.py --mode benchmark
```

Prvý príkaz overí po 2 otázky na llama.cpp, Ollame, LM Studio a MLX-LM, vrátane energie (sudo).
Po úspešnom overení druhý príkaz spustí 100 otázok na všetkých štyroch frameworkoch,
každý 3× (1200 meraných požiadaviek), s energiou a záverečnou analýzou.
GGUF frameworky používajú Gemma 4 E4B Q4_K_M, MLX-LM jeho MLX 4-bit variant. Použije limit 2048 výstupných tokenov a pevne
uloženú náhodnú vzorku (seed 42). Kontrolné bloky réžie sa v týchto režimoch
nespúšťajú. Na Macu vyžadujú napájanie; spúšťač zabráni nečinnému uspatiu.
Nechať otvorené veko a terminál. `--verbose` vypisuje výsledok každej otázky;
`--dry-run` iba ukáže plán. Vzorka sa uloží až pri skutočnom spustení.

Modely sa načítavajú postupne. Pred prvým behom skript vyloží už načítané modely
vo vybraných službách Ollama a LM Studio. Po každom behu overí prázdny zoznam
modelov služby alebo zánik celej vlastnej procesovej skupiny a uvoľnenie portu.
Až potom začne ďalší framework; pri neoverenom vypnutí sériu zastaví.
Už bežiaci samostatný llama.cpp/MLX server treba pred testom ukončiť.
Kontroly prebiehajú mimo meraných požiadaviek a platia pre quick aj benchmark.

Celý postup jedným príkazom (kontrola prostredia, réžia A–B–B–A, na Macu aj
variant s energiou, pilot vybraných frameworkov, analýza a porovnanie réžie):

```bash
python3 skripty/spusti_merania.py
```

V režime full na Macu predvolene 20 behov po 10 otázok. `--dry-run` iba ukáže plán;
`--len-rezia --bez-energie` spustí kratšiu kontrolu so 4 behmi bez sudo.
Skript použije aktuálny Python interpreter; musí v ňom byť dostupný `psutil`.
Pri chybe zastaví ďalšie merania a vyhodnotí uložené dáta.
Pokračovanie: `python3 skripty/spusti_merania.py --resume vysledky/seria_<čas>_<ID>`.
Hotové bloky preskočí, nedokončený blok zopakuje celý pri pôvodných nastaveniach.

```bash
python3 skripty/analyza.py --legacy archiv/stare_vysledky/pilot_2026-09
python3 -m unittest discover -s tests -v
```

Výsledky analýzy sú v `analyza_out/`: súhrn, audit odpovedí, opakovania a kategórie.
Primárne skóre je striktné, vedľa neho sa uvádza normalizované percentuálne skóre.
Nové prompty explicitne žiadajú percentá ako desatinné pomery.

Grafy z dokončenej série (vektorové PDF a PNG s 300 dpi, bez spustenia modelov):

```bash
python3 skripty/grafy.py analyza_out/seria_2026-11-10_005425_2ffc40
```

Použite Python s Matplotlib (`python3 -m pip install 'matplotlib>=3.10'` vo virtuálnom
prostredí, ak knižnica chýba). Grafy sa uložia do podpriečinka `grafy/`; voľba
`--out` umožňuje zadať iný cieľ. Skript očakáva jednu sériu s rovnakou vzorkou
otázok na jednej platforme a jednou konfiguráciou na framework.

Presnosť, kategórie a dĺžky odpovedí sú z prvého dokončeného behu každého
frameworku. Čas, energia a pamäť používajú priemer behov a výberovú smerodajnú
odchýlku, ak sú dostupné aspoň dve hodnoty. Pri použití grafov v práci uveďte,
že MLX-LM používa odlišné kvantizované váhy.

Podrobný postup vrátane kontroly réžie monitoringu:
[docs/MERANIE_a_analyza.md](docs/MERANIE_a_analyza.md).
Audit existujúceho pilotu: [docs/archiv/AUDIT_pilot_2026-10-15.md](docs/archiv/AUDIT_pilot_2026-10-15.md).
Pre merania použiť `--quiet`; `--no-monitor` je kontrolný variant bez senzorov.
Na Macu sa ioreg predvolene číta raz za sekundu, ostatné senzory každých 0.2 s.
`archiv/finqa_test.py` zostáva starým samostatným pilotným nástrojom s pôvodným skórovaním;
novú metodiku používa `compare_frameworks.py` spolu s `skripty/datasety/finqa.py`.
