# BookSQL v benchmarku

BookSQL pridáva samostatnú úlohu text-to-SQL. Zdieľa streaming, sekvenčné
spúšťanie a overené vyloženie modelov, monitoring, vzorkovanie a analýzu s FinQA.
Implementácia používa štandardnú knižnicu Pythonu. Sťahovanie používa voliteľné
`huggingface_hub`. Reálne modelové merania spúšťa používateľ.

## Získanie dát

1. Prihlásiť sa na <https://huggingface.co/datasets/Exploration-Lab/BookSQL>.
2. Prijať podmienky/odoslať žiadosť a počkať na prístup. Prihlásenie do CLI
   samo osebe neudeľuje prístup k datasetu.
3. V koreni projektu:

```bash
.venv/bin/python -m pip install huggingface_hub
.venv/bin/hf auth login
.venv/bin/hf download Exploration-Lab/BookSQL --repo-type dataset --local-dir data/booksql/raw
```

Predvolené súbory sú `data/booksql/raw/BookSQL/val.json` a
`data/booksql/raw/BookSQL/accounting.sqlite`. Surové dáta sú gitignored.
CSV tabuľky nie je potrebné importovať, použije sa poskytnutá SQLite databáza.
Zverejnený test split nemá referenčné SQL pre lokálne skórovanie. Preto sa používa
**val**, čo treba výslovne uviesť v práci. Dataset je CC-BY-NC-SA-4.0; citovať
[článok BookSQL](https://aclanthology.org/2024.naacl-long.28/) a dodržať
[podmienky datasetu](https://huggingface.co/datasets/Exploration-Lab/BookSQL).

## Najprv overiť dáta, bez modelov

JSON adaptér normalizuje skutočný Hugging Face formát `Query` (otázka),
`SQL` (referencia), `Levels` (náročnosť) aj formát `question`/`query`.
Ak ID chýba, vznikne `booksql:val:<index od 0>`; hash celého súboru sa ukladá,
preto sa nemení poradie ani obsah vzorky. Surové JSON súbory sa neprepisujú.
Testovacie záznamy bez referenčného SQL adaptér odmietne.

BookSQL obsahuje relatívne dátumy. Povinný `--sql-now YYYY-MM-DD` určuje pevný
UTC dátum v prompte aj pri vykonávaní referenčného a vygenerovaného SQL.
Zvolený dátum je **2023-04-26** = posledný deň transakcií v databáze
(transakcie 1993-04-26 až 2023-04-26). Kontrola 7. 12. 2026 ukázala, že výber dátumu
medzi rokmi 2020 a 2023 nemení počet prázdnych/NULL referencií vo vzorke; hlavný
problém je veľkosť písmen (nižšie). Dátum zmraziť pre všetky série.

```bash
.venv/bin/python skripty/compare_frameworks.py --dataset booksql \
  --sql-now 2023-04-26 --n 10 --validate-only
```

Kontrola otvorí databázu read-only, načíta schému a vykoná referencie vybraných
otázok. Vypíše počet prázdnych a úplne NULL výsledkov; nemení modelové služby,
nespúšťa sudo ani nezapisuje výsledkové priečinky. Pri chybnej referencii zastaví
prípravu; nič ticho nevynecháva. Iné cesty: `--data ... --database ...`.

## Meranie po úspešnej validácii

Vo všetkých príkazoch použiť ten istý zvolený referenčný dátum:

```bash
# Kontrola plánu a referenčných SQL, bez inferencie a zápisu.
.venv/bin/python skripty/spusti_merania.py --dataset booksql \
  --sql-now 2023-04-26 --mode quick --dry-run

# 2 otázky × všetky štyri Mac frameworky × 1 opakovanie.
.venv/bin/python skripty/spusti_merania.py --dataset booksql \
  --sql-now 2023-04-26 --mode quick

# 100 otázok, seed 42, pevný sample.json, 4 frameworky × 3 opakovania.
.venv/bin/python skripty/spusti_merania.py --dataset booksql \
  --sql-now 2023-04-26 --mode benchmark --n 100
```

Na Macu quick aj benchmark používajú energiu, vyžadujú napájanie a môžu vyžiadať
sudo. Výstupný limit je 2048 tokenov. Režim full zostáva dostupný aj s kontrolou
réžie. `--resume <priečinok série>` preberá pôvodnú databázu, dátum aj SQL limity.
Ako pri FinQA, neúplný blok sa opakuje celý; staré surové behy zostávajú zachované.

## Skóre a náklady

- Model dostane kompletnú schému databázy a otázku, bez referenčného SQL,
  referenčných výsledkov či príkladov z tréningu. Generuje jeden SELECT/WITH.
- Referenčné SQL sa vyhodnotí pred načítaním modelov. Vygenerované SQL sa
  vyhodnotí **až po overenom vyložení modelu a zastavení monitoringu**.
- `requests.jsonl` sa priebežne ukladá s `parse_status=pending_execution` a
  nevyhodnoteným skóre. Po vyložení vznikne `evaluation.json` s execution skóre,
  chybami SQL a hashom pôvodného `requests.jsonl`. Surové odpovede sa neprepisujú.
- `analyza.py` spojí tieto dva súbory a kontroluje hash, ID a verziu skórovania.
  Neúplné/chýbajúce vyhodnotenie sa neagreguje. SQL chyby sú nesprávne odpovede,
  HTTP chyby zostávajú osobitne. Všetky pokusy zostávajú v menovateli.
- Čas, energia a čas/energia na správnu odpoveď sú **iba cena inferencie**.
  Nezahŕňajú predvýpočet referencií ani vykonávanie generovaného SQL.

Metrika je **lokálna execution accuracy na jednej databáze**, nie oficiálne
leaderboard skóre a nie dôkaz všeobecnej ekvivalencie SQL. Hodnoty sú porovnané
presne (SQLite 1 a 1.0 sú rovnaké); bez FinQA tolerancie 1 % a percentuálnej
normalizácie. Poradie stĺpcov, duplicity, NULL a veľkosť písmen textov sa zachovávajú.
Bez ORDER BY v referencii sa porovná multiset riadkov. Ak referencia obsahuje
ORDER BY aj vo vnorenom dotaze, konzervatívne sa vyžaduje poradie celého výsledku.
Prázdne/NULL výsledky sa vykazujú pre audit; môžu zakryť nesprávny dotaz.

## Normalizácia literálov a filter vzorky (skóre `booksql-execution-1.1`)

Kontrola celého val (7605 otázok, dátum 2023-04-26) ukázala:

| Referenčné SQL | pôvodne | po normalizácii literálov |
|---|---:|---:|
| neprázdny výsledok (informatívne) | 1373 (18 %) | 3320 (44 %) |
| prázdny výsledok | 2694 | 1042 |
| iba NULL | 2536 | 2224 |
| chyba (nevyplnené šablóny `[number]`, `""meno""`, limit riadkov) | 1002 | 1019 |

Val obsahuje iba úrovne medium a hard (žiadne easy).

- **Príčina prázdnych výsledkov:** v databáze sú všetky texty malými písmenami
  (`michael smith`, `invoice`), referencie používajú `"Aaron Allen"`, `'Rental'`.
  SQLite porovnáva texty citlivo na veľkosť písmen.
- **Normalizácia:** ak `text_is_lowercase()` overí, že žiadna textová hodnota v DB nemá
  veľké písmená, textové literály v referencii **aj** vo vygenerovanom SQL sa pred
  vykonaním zmenia na malé písmená. Literály s `%` sa nemenia (formáty `strftime`,
  vzory `LIKE`, ktoré sú v SQLite pre ASCII aj tak necitlivé na veľkosť). Skutočne
  vykonané SQL modelu sa ukladá ako `executed_sql`. Prompt sa nemenil.
  Pri DB s veľkými písmenami sa nenormalizuje (`literal_normalisation: null`).
- **Filter vzorky:** použijú sa iba otázky, ktorých (normalizovaná) referencia vráti
  neprázdny a nie úplne NULL výsledok. Prázdna referencia by uznala aj mnohé nesprávne
  dotazy. Benchmark: celé val sa zamieša so seedom 42 a vezme sa prvých `n`
  informatívnych otázok; quick/full: prvých `n` informatívnych v poradí súboru.
  Počty vynechaných podľa dôvodu sú v `seria.json` (`sample_selection`) a v
  `run.json` (`dataset.selection`). Explicitná `--sample` s neinformatívnou otázkou
  sa odmietne ešte pred načítaním modelov.
- Pre seed 42 a n=100 sa prejde 214 otázok (vynechané 62 iba NULL, 31 prázdnych,
  21 chýb); vzorka má 57 medium a 43 hard otázok, 18 s ORDER BY.
- V práci uviesť ako **obmedzenie a odchýlku od oficiálneho vyhodnotenia**: lokálna
  execution accuracy na filtrovanej podmnožine val, s normalizáciou literálov.
- Staršie behy so skóre `booksql-execution-1.0` (quick 27. 11. 2026) analýza načíta
  s upozornením; s novými behmi sa neporovnávajú.


SQLite používa read-only pripojenia, authorizer, vypnuté extensions a limity.
Predvolene 5 s na dotaz, 10 000 výsledkových riadkov, 16 MiB na výsledok a 1 MiB
na hodnotu. Prekročený limit sa neskóruje na skrátenom výsledku. Úprava:
`--sql-timeout 15 --sql-max-rows 20000`; parametre zaznamenať a zachovať.
Funkcie random/randomblob a timezone modifikátory localtime/utc sa nepovoľujú.
Časové funkcie používajú pevný dátum o 00:00:00 UTC. Databáza musí byť uzavretý
snapshot bez WAL súboru. Hash databázy, schéma a SQLite verzia sú v run.json.

Výstupy analýzy: `suhrn.csv`, `audit_odpovedi.csv`, `opakovania.csv`, `kategorie.csv`
a `suhrn.md`. Stĺpec `presnost_execution` a `metrika=local_execution` označujú
BookSQL. Historické stĺpce striktne/normalizované obsahujú pre BookSQL rovnaké
execution skóre pre kompatibilitu. Datasety nepoolovať. `grafy.py` s jednou sériou kreslí len FinQA. Pri viacerých
sériách (`grafy.py <analyza_A> <analyza_B> ...`) vytvorí spoločné porovnanie, kde má
FinQA aj BookSQL vlastný panel s vlastnou metrikou (striktná presnosť / execution accuracy).

## Overenie implementácie

```bash
python3 -m unittest discover -s tests -v
```

Testy používajú malú syntetickú účtovnú DB: načítanie, prompt bez úniku referencie,
pevný dátum, read-only SQL, timeout/limity, duplicity/NULL/poradie, chybný referenčný
SQL, launcher dry-run a celý mock beh → vyloženie → evaluation.json → analýza.
Nie je to výsledok na skutočnom BookSQL ani overenie živých modelových serverov.
