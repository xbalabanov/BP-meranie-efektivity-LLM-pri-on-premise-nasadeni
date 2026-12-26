# Metodika merania a analýzy

## Rýchle overenie a benchmark

Mac pripojiť k napájaniu, nechať otvorené veko a spustiť:

```bash
python3 skripty/spusti_merania.py --mode quick
```

Po 2 otázky na llama.cpp, Ollame, LM Studio a MLX-LM, jedno opakovanie, limit 2048 tokenov,
monitorovanie pamäte, časov aj energie cez powermetrics (sudo). Slúži na funkčné overenie
spustenia serverov, odpovedí, zápisu, senzorov a analýzy; nepotvrdzuje presnosť na väčšej
sade. Pri kontrole výsledkov pozrieť aj úplnosť pokrytia energie. Samostatná warm-up otázka nie je v meranom počte.

Po úspešnom dokončení (`Stav meraní: completed`, `Analýza: completed`):

```bash
python3 skripty/spusti_merania.py --mode benchmark
```

Predvolene 100 otázok × 4 frameworky × 3 opakovania. Tri GGUF frameworky používajú
Gemma 4 E4B Q4_K_M; MLX-LM používa mlx-community/gemma-4-e4b-it-4bit.
Požadovaný kontext je 16384 a limit 2048 výstupných tokenov je vo všetkých behoch
rovnaký. Orezané odpovede majú `finish_reason = length`.

Vzorka je rovnomerný náhodný výber bez opakovania zo súboru test.json, seed 42;
nie je to stratifikovaná vzorka. ID aj ich poradie sa pred spustením servera
uložia do `sample.json` danej série. Všetky frameworky a opakovania používajú
presne tento zoznam. Vlastnú vzorku možno určiť cez `--sample`; iný počet cez
`--n`, iný seed cez `--seed`. Výber vzorky sa neriadi nameranými výsledkami.

Energia sa na Macu meria cez powermetrics (sudo), vzorky sa posielajú s riadkovým bufferovaním. `caffeinate -i -s` chráni
pred nečinným uspávaním počas merania; nenahrádza napájanie ani otvorené veko.
Pri bateriovom napájaní sa tieto dva režimy zastavia ešte pred spustením modelu.
Zobrazenie jednotlivých otázok zapne `--verbose`; tichý režim aj tak zapisuje
každú požiadavku ihneď do JSONL. Analýza sa vytvorí na konci alebo po prerušení.

`--mode benchmark` je predvolený, ak sa režim neuvedie. `--resume` zopakuje neúplnú
sériu celú, nepridáva iba chýbajúce otázky.

Pravidlá vyhodnotenia:

- Primárna presnosť je striktne v rovnakej číselnej mierke; vedľa nej sa uvádza normalizované skóre ×100/÷100. Tolerancia zostáva 1 %, pri nule 1e-6. Nie je to oficiálny programový evaluator FinQA.
- Prompty explicitne žiadajú percentá a rozdiely percentuálnych bodov ako desatinné pomery (14.46 % → 0.1446).
- Čas a energia na správnu odpoveď zahŕňajú merané požiadavky vrátane chýb. Načítanie a warm-up sa evidujú osobitne.

## Analýza uložených dát

Spustiť z koreňa projektu:

```bash
python3 skripty/analyza.py --input vysledky/seria_<…>/behy --out analyza_out/seria_<…>
```

Výstupy v `analyza_out/` (kedykoľvek sa dajú znova vytvoriť z `vysledky/`):

| Súbor | Obsah |
|---|---|
| suhrn.csv | Jeden riadok na beh, obe presnosti, časy, tokeny, pamäť, energia a upozornenia |
| audit_odpovedi.csv | Celé odpovede, pôvodné aj nové skóre, parse_status, scale_only |
| opakovania.csv | Zhodné konfigurácie: časové priemery a výberové SD, presnosť prvého behu, rozdielne odpovede |
| kategorie.csv | Presnosť podľa odvodenej kategórie otázky |

Upozornenia k behom a nečitateľné behy sa vypíšu aj do terminálu.

Filtre: `--platform m5`, `--framework ollama`, `--model <presné-ID>`.
Surové priečinky behov sa nemenia. Analyzátor vždy znovu vyhodnocuje úplnú odpoveď
a pôvodné hodnoty zachová ako `recorded_*`.

Neúplné a zlyhané behy zostávajú viditeľné, ale neagregujú sa ako opakovania.
`running` sa považuje za neúplný (môže ešte bežať alebo byť tvrdo ukončený).
Počet pokusov vychádza z čitateľných riadkov JSONL, nie z priebežného počítadla.
Pri 0 správnych odpovediach je cena za správnu odpoveď nedefinovaná, nie nula.
Poškodený riadok a chýbajúce údaje sú označené.

## Rýchlosť a energia nad idle

- **Tok/s** = súčet (výstupné tokeny − 1) / súčet (čas − TTFT), iba s počtom tokenov
  zo servera. Je to odhad na strane klienta, nie čistá rýchlosť enginu.
- **Idle** = stav počas 5 s pred štartom servera. Energia nad idle = energia −
  idle výkon × čas požiadaviek.
- Energia na NVIDIA sa berie z kumulatívneho počítadla NVML; ak chýba, integruje sa výkon.

## Pamäť

Pamäť sa uvádza v dvoch oddelených stĺpcoch, ktoré sa **nesčítavajú**:

- **Pamäť modelu** (`pamat_modelu_mb`, maximum počas meraných požiadaviek): na NVIDIA
  VRAM procesov servera z NVML (záloha: VRAM karty nad idle), vrátane CUDA kontextu
  a KV cache; na Apple pamäť systému nad kľudovým stavom, lebo RSS ani phys_footprint
  nevidia váhy v GPU bufferoch namapovaných zo súboru. vLLM si VRAM alokuje vopred
  podľa `--gpu-memory-utilization`, jeho hodnota nie je potreba modelu.
- **RAM hosta** (`ram_hosta_mb`, len NVIDIA): RSS procesov servera počas požiadaviek.
  Obsahuje aj stránky GGUF namapovaného cez mmap; počas načítania RSS dočasne dosahuje
  veľkosť modelu, preto starší súčet RSS + VRAM model započítal dvakrát.

Obe hodnoty existujú aj „po načítaní“ (od načítania po koniec warm-upu), čo je na Macu
najbližšie ku kľudovému stavu. Metóda je v `pamat_modelu_metoda`.

## Réžia monitoringu

Lacné senzory a CSV sa štandardne vzorkujú každých 0.2 s. Náročnejší Mac `ioreg`
sa spustí najskôr po 1 s od posledného spustenia (`--sensor_interval 1`).
Medzi jeho vzorkami zostávajú GPU bunky prázdne; stará hodnota sa nevydáva za
nové meranie. Redší zber môže minúť krátku pamäťovú špičku, preto sa uvádzajú
maximum **zachytených vzoriek** a interval senzora. Pre detailnú diagnostiku
pamäte možno použiť `--sensor_interval 0.2` v osobitnom behu.

Zoznam procesov sa obnovuje každé 2 s aj vtedy, keď je prázdny. Štart krátko
žijúceho procesu môže preto uniknúť. Nedostupné senzory sa zaznamenajú ako chyby,
nie nulové hodnoty. Pri oneskorení sa vzorky nedobiehajú sériou okamžitých volaní.
Prompty a kategórie sa pripravujú pred meraním; `--quiet` vypína výpis každej
odpovede. Hash modelu sa naďalej počíta až po jeho vypnutí.

Každá požiadavka aj vzorka sa naďalej flushuje. Flush nie je fsync ani záruka
prežitia výpadku napájania. Zber zostáva v samostatnom Python vlákne: jeho GIL,
OS senzory, súborové operácie a samotný klient stále môžu ovplyvniť inferenciu.
Zníženie počtu volaní senzora nie je dôkaz nulového vplyvu na model.

## Spúšťač série

Spúšťač skontroluje konfiguráciu, dataset, `psutil` a spúšťacie príkazy. Použije
bežiacu Ollamu alebo spustí lokálnu službu `ollama serve`. Overí dostupnosť
modelu Ollama bez inferencie; chýbajúci model treba najprv stiahnuť podľa vypísaného
príkazu. Pre llama.cpp musia byť váhy tiež v lokálnej cache, inak jeho existujúci
príkaz `-hf` môže počas štartu sťahovať dáta. Pre energetické behy na Macu
vyžiada sudo; celý spúšťač netreba spúšťať cez sudo.

Predvolený plán na Macu má 12 behov (llama.cpp + Ollama + LM Studio + MLX-LM, po
3 opakovania). Na NVIDIA sa energia berie z NVML; musí byť nainštalované `pynvml`.

Voľby spúšťača:

- `--dry-run`: iba plán, bez služieb, sudo či nových súborov.
- `--resume vysledky/seria_<čas>_<ID>`: pokračovať v existujúcej sérii; možno kombinovať s `--dry-run`.
- `--bez-energie`: na Macu vynechať powermetrics.
- `--n 20`, `--reps 3`, `--sample sample.json`, `--config config/frameworks_mac.json`.
- `--frameworks llama.cpp,ollama,lmstudio,mlx-lm`: predvolený Mac výber; možno ho zúžiť.

Každé spustenie vytvorí `vysledky/seria_<čas>_<ID>/`: kópiu konfigurácie,
`seria.json` s plánom a stavmi krokov, priečinok `behy/` so surovými dátami a
prípadne log vlastnej služby Ollama. Analýza tejto série sa uloží osobitne do
`analyza_out/seria_<čas>_<ID>/`. Globálny `analyza.py` vie načítať aj takto vnorené priečinky behov.

Medzi meraniami spúšťač neanalyzuje výsledky, iba uloží stav kroku; počas merania
blokujúco čaká na benchmark. Pri chybe API, neúplnom behu či Ctrl+C zastaví ďalšie
merania a následne vyhodnotí dostupné dáta.
Pri Ctrl+C nechá benchmarku čas na uloženie dát a vypnutie jeho servera. Službu
Ollama vypne iba vtedy, keď ju sám spustil.

Pokračovanie po chybe alebo prerušení:

```bash
python3 skripty/spusti_merania.py --resume vysledky/seria_<čas>_<ID>
```

Nedokončenú sériu zopakuje celú od začiatku. Pôvodné surové behy zostávajú na disku
a v celkovom súhrne, predchádzajúce pokusy sa uložia do `seria.json`. Pri `--resume` sa
preberú pôvodné nastavenia, dataset a kópia konfigurácie; nemožno zároveň meniť počet otázok či
frameworky. Kód skriptov sa použije aktuálny a jeho hash sa zaznamená pri nových behoch.

Benchmarkové podprocesy na macOS/Linux zdieľajú riadiaci terminál spúšťača.
`sudo` si tak môže vypýtať heslo aj po vypršaní predchádzajúcej autorizácie.
Heslo sa nečíta v Pythone, neposiela cez `sudo -S` ani neukladá.

Predvolené poradie frameworkov sa medzi opakovaniami rotuje. Spoločný prefix promptu
môžu frameworky cachovať odlišne; porovnanie zachytáva ich bežné správanie pri tejto
sekvencii požiadaviek.

## Kontrolný experiment réžie

Overuje, či monitoring sám nespomaľuje model. Spúšťa sa ručne týmito príkazmi:
A = bez monitoringu, B = s monitoringom.

Na Macu zatvoriť iné aplikácie zaťažujúce CPU/GPU, pripojiť napájanie a použiť
rovnaký lokálne stiahnutý model. Pre porovnanie použiť A–B–B–A; každý príkaz má
jedno opakovanie a vlastné načítanie. Medzi nimi neanalyzovať ani negenerovať grafy.
Najprv porovnať základný monitoring bez powermetrics:

```bash
python3 skripty/compare_frameworks.py --only ollama --n 10 --reps 1 --quiet --no-monitor --note "rezia A1"
python3 skripty/compare_frameworks.py --only ollama --n 10 --reps 1 --quiet --note "rezia B1"
python3 skripty/compare_frameworks.py --only ollama --n 10 --reps 1 --quiet --note "rezia B2"
python3 skripty/compare_frameworks.py --only ollama --n 10 --reps 1 --quiet --no-monitor --note "rezia A2"
python3 skripty/analyza.py
```

Porovnať čas požiadaviek, TTFT a generovanie tok/s; skontrolovať, že odpovede a
počty tokenov sa nezmenili. Relatívny rozdiel časov je
`100 × (priemer B / priemer A − 1)`. Dve opakovania sú len orientačné; pri
rozptyle porovnateľnom s rozdielom pridať ďalší blok v opačnom poradí.

Potom zopakovať A–B–B–A s `--power` pridaným do oboch B príkazov, aby sa odmeral
aj vplyv powermetrics. Sudo autorizuje používateľ vo svojom termináli. `--power`
a `--no-monitor` sú navzájom vylúčené. Na NVIDIA normálny monitoring už zahŕňa NVML výkon.

## Energia a vzorkovanie

Energia sa integruje lichobežníkovo v intervaloch požiadaviek s interpoláciou na
hraniciach. Nepoužíva sa extrapolácia ani most cez medzeru väčšiu ako tri intervaly.
Neúplné pokrytie vedie k prázdnej energii a je uvedené ako podiel pokrytia.
Mac výkon je CPU+GPU+ANE, NVIDIA výkon je GPU; nejde o rovnakú meraciu hranicu
ani o spotrebu celého počítača. Energiu takto nemožno prezentovať ako priame
porovnanie celkovej energetickej účinnosti oboch strojov.

`power_t` označuje prijatie vzorky. Powermetrics hlási intervalový priemer, takže
interpolovaná energia je odhad s neistotou hraníc rádovo intervalu vzorkovania.
Krátke odpovede preto vyžadujú opatrnú interpretáciu. Opakovane čítané hodnoty s rovnakým `power_t` sa neduplikujú.
Pri súbežnosti >1 sa integruje celé okno benchmarku bez dvojitého započítania
prekrývajúcich sa požiadaviek; aktuálny runner stále používa concurrency=1.

## Nastavenie frameworkov na Macu

- **Rovnaký model:** llama.cpp, Ollama a LM Studio používajú ten istý súbor GGUF. LM Studio
  má naň symbolický odkaz (`lms import --symbolic-link`), ktorý prestane fungovať, ak sa
  vyčistí cache Hugging Face. Zhodu potvrdzuje SHA-256 v `run.json`.
- **MLX-LM** používa inú kvantizáciu (MLX 4-bit), jeho rozdiel voči GGUF preto nie je čistým
  vplyvom frameworku. Limit kontextu sa mu cez príkazový riadok nenastavuje; `context`
  v `run.json` je požadovaná hodnota.
- **LM Studio** má v konfigurácii kontext 16384, plný GPU offload a jednu paralelnú predikciu.
  Predvolený `repeat_penalty` je 1.1, preto je nastavený na 1.0 ako pri llama.cpp a Ollame.
  V `lms load` sa uvádza `modelKey` z `lms ls --json`, nie cesta k súboru.
- **Vypnutý reasoning:** LM Studio dostáva `reasoning_effort: "none"`, MLX-LM
  `enable_thinking: false`, Ollama `think: false` a llama.cpp `--reasoning off`.
  Pri kontrole behu musí platiť `reasoning_chars = 0`.

## Načítanie a uvoľnenie modelov

- Pred prvým načítaním sa vyložia všetky modely vo vybraných službách Ollama a LM Studio.
- Ollama uvoľní model požiadavkou s `keep_alive=0`; stav potvrdí prázdne `/api/ps`.
- LM Studio sa uvoľní cez `lms unload --all`, stav overí `lms ps --json`. Potom sa zastaví server.
- Pri llama.cpp, MLX-LM a vLLM sa čaká na koniec celej skupiny procesov a uvoľnenie portu.
- Už bežiaci server sa nepreberá. Ak je port obsadený, test skončí pred načítaním váh.
- Ak sa uvoľnenie nepodarí, beh je označený ako `failed` a ďalší framework sa nespustí.
  Uložené odpovede zostanú zachované.

Tieto kontroly prebiehajú mimo meraných požiadaviek.

## Overenie kódu bez modelu

```bash
python3 -m unittest discover -s tests -v
```
