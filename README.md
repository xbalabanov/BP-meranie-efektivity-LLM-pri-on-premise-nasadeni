# BP – meranie efektivity LLM pri on-premise nasadení

Testovacie skripty k bakalárskej práci *Analýza efektivity veľkých jazykových modelov pri on-premise nasadení*.
Ten istý test (FinQA alebo BookSQL) sa spustí postupne na viacerých inferenčných frameworkoch a meria sa
čas, energia, pamäť a presnosť. Repozitár synchronizuje testy medzi MacBookom a školským serverom.

| | MacBook Pro | Školský server `csi-compute-1` |
|---|---|---|
| Hardvér | Apple M5, 16 GB unified memory | NVIDIA RTX 4090 24 GB (meria sa GPU 0), Threadripper PRO 7965WX |
| Frameworky | llama.cpp, Ollama, LM Studio, MLX-LM | llama.cpp, Ollama (port 11435), vLLM |
| Energia | `powermetrics` (CPU+GPU+ANE, sudo) | NVML (len GPU) |
| Konfigurácia | `config/frameworks_mac.json` | `config/frameworks_linux.json` |

Konfigurácia sa vyberie automaticky podľa OS. Prehľad uložených sérií (finálne, piloty, diagnostika):
[vysledky/PREHLAD.md](vysledky/PREHLAD.md).

## Štruktúra

```
skripty/
  spusti_merania.py     séria meraní: quick / benchmark, kontrola prostredia, analýza na konci
  compare_frameworks.py jeden beh = framework × opakovanie (run_one, main)
  meranie/              pomocne, konfiguracia, klienti (OpenAI/Ollama streaming), monitor (senzory),
                        servery (štart, zastavenie, overené uvoľnenie), metadata (run.json)
  datasety/             finqa (prompt, skórovanie), booksql (SQL vykonanie, skórovanie), nacitanie (vzorky)
  analyza.py            súhrn, audit odpovedí, opakovania, kategórie (len z uložených dát)
  grafy.py              grafy jednej série alebo porovnanie viacerých
  zhoda_odpovedi.py     zhoda odpovedí dvoch behov + McNemar; --matica pre všetky dvojice
  rozsir_vzorku.py      pevné vzorky v data/vzorky/
config/                 frameworks_mac.json, frameworks_mac_qwen.json, frameworks_linux.json;
                        diagnostika/ = jednorazové diagnostické konfigurácie
data/finqa/             FinQA (MIT, github.com/czyssrs/FinQA) – v gite
data/booksql/           BookSQL – sťahuje sa zvlášť, viď docs/BOOKSQL.md
data/vzorky/            pevné vzorky otázok (finqa_200, booksql_200, …)
vysledky/               série meraní; jeden priečinok behu = run.json, requests.jsonl, monitor.csv, server.log
analyza_out/            výstupy analýzy podľa sérií (pregenerovateľné)
docs/                   návody a metodika; archiv/ = staré handoffy a audit pilotu
archiv/                 finqa_test.py (starý pilotný nástroj) a stare_vysledky/ (pilot zo septembra)
tests/                  unittest, bez skutočných modelov (podvrhnuté servery)
```

Skripty používajú len štandardnú knižnicu Pythonu; voliteľne `psutil`, `pynvml` (NVIDIA) a `matplotlib` (grafy).

## Postup

```bash
git pull
python3 skripty/spusti_merania.py --mode quick --reps 2        # 2 otázky na framework, funkčná kontrola
python3 skripty/spusti_merania.py --mode benchmark --reps 2 --sample data/vzorky/finqa_200.json
git add vysledky analyza_out && git commit -m "beh: <platforma> <dataset>" && git push
```

- Každý test aspoň 2 opakovania; ak sa výsledky opakovaní líšia, 3.
- BookSQL: `--dataset booksql --sample data/vzorky/booksql_200.json --sql-now 2023-04-26` (príprava dát v
  [docs/BOOKSQL.md](docs/BOOKSQL.md)).
- Iný model alebo podmnožina frameworkov: `--config config/frameworks_mac_qwen.json`, `--frameworks llama.cpp,ollama`.
- `--dry-run` len vypíše plán; `--verbose` vypisuje každú otázku; `--resume vysledky/seria_<…>` dokončí prerušenú sériu.
- Na Macu treba napájanie a otvorené veko (spúšťač zabráni uspatiu), energia si vypýta sudo.
  Na serveri pred meraním spustiť Ollamu na porte 11435 pripnutú na GPU 0 ([docs/NAVOD_skolsky_PC.md](docs/NAVOD_skolsky_PC.md)).

Frameworky bežia **postupne**: každý beh spustí vlastný server (studený štart), urobí warm-up mimo vzorky,
odmeria otázky a server zastaví. Ďalší framework začne až po overení, že model je z pamäte uvoľnený;
inak sa séria zastaví. Už bežiaci samostatný llama.cpp/MLX server treba pred meraním ukončiť.

## Zopakovanie merania na inom počítači

Kód je rovnaký pre všetky počítače. Súbory v `config/` popisujú konkrétne zariadenie, preto v nich treba skontrolovať:

- `model_file` (iba LM Studio): celá cesta k súboru GGUF, bez skratky `~`. Slúži na výpočet hashu modelu.
- `base_url` a `start_cmd`: porty a príkazy na spustenie serverov.
- `model`: názov modelu, ako ho pozná daný framework.

Nastavenie sa overí najprv pomocou `--dry-run` (modely sa nespúšťajú) a potom krátkym testom `--mode quick`.
Či sa použil rovnaký model, dáta a kód, ukážu hashe uložené v `run.json` každého behu.
Presnosť by mala vyjsť podobne, časy a energia závisia od hardvéru a verzií frameworkov.

## Analýza

```bash
python3 skripty/analyza.py --input vysledky/seria_<…>/behy --out analyza_out/seria_<…>
python3 skripty/grafy.py analyza_out/seria_<…>                       # grafy jednej série
python3 skripty/grafy.py analyza_out/<A> analyza_out/<B> --out <cieľ>  # porovnanie viacerých
python3 skripty/zhoda_odpovedi.py vysledky/seria_<…>/behy --matica     # zhoda odpovedí medzi behmi
python3 -m unittest discover -s tests
```

`spusti_merania.py` spustí analýzu série automaticky. Primárne skóre je striktné, normalizované sa uvádza vedľa.
Opakovania sa párujú podľa hashu meraného kódu (`script_version.code_sha256`), konfigurácie a nastavení, nie podľa
git commitu. Metriky (tok/s, TTFT, čas a energia na správnu odpoveď, pamäť) a ich obmedzenia:
[docs/MERANIE_a_analyza.md](docs/MERANIE_a_analyza.md).

Známe obmedzenia: MLX-LM a vLLM používajú iné váhy než GGUF (MLX 4-bit, vLLM BF16); energia na Macu a na serveri
má inú hranicu merania; pamäť na Macu (unified memory) nemá spoľahlivú procesovú metriku.
