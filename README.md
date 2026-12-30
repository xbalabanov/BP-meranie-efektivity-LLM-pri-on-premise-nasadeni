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

Konfigurácia sa vyberie automaticky podľa OS. Prehľad uložených sérií:
[vysledky/PREHLAD.md](vysledky/PREHLAD.md).

## Štruktúra

```
skripty/
  spusti_merania.py     séria meraní: quick / benchmark, kontrola prostredia, analýza na konci
  compare_frameworks.py jeden beh = framework × opakovanie (trieda Run, main)
  meranie/              pomocne, konfiguracia, klienti (OpenAI/Ollama streaming), monitor (senzory),
                        servery (štart, zastavenie, overené uvoľnenie), metadata (run.json)
  datasety/             finqa (prompt, skórovanie), booksql (SQL vykonanie, skórovanie), nacitanie (vzorky)
  analyza.py            súhrn, audit odpovedí, opakovania, kategórie (len z uložených dát)
  grafy.py              šesť grafov do práce zo sérií z PC a Macu (PDF, PNG a hodnoty.csv)
  zhoda_odpovedi.py     zhoda odpovedí dvoch behov + McNemar; --matica pre všetky dvojice
  rozsir_vzorku.py      pevné vzorky v data/vzorky/
config/                 frameworks_mac*.json (MacBook), frameworks_linux*.json (server), jeden súbor na model
data/finqa/             testovacia časť FinQA (MIT, github.com/czyssrs/FinQA)
data/booksql/           BookSQL sa sťahuje zvlášť, viď docs/dataset_booksql.md
data/vzorky/            pevné vzorky otázok (finqa_200, booksql_200)
vysledky/               série meraní; priečinok behu = run.json, requests.jsonl, monitor.csv, server.log
analyza_out/            výstupy analýzy podľa sérií (dajú sa znova vytvoriť)
docs/                   metodika_merania, dataset_booksql, navod_server
tests/                  unittest, bez skutočných modelov (podvrhnuté servery)
```

Skripty používajú len štandardnú knižnicu Pythonu; voliteľne `psutil`, `pynvml` (NVIDIA) a `matplotlib` (grafy).

## Postup

```bash
git pull
python3 skripty/spusti_merania.py --mode quick                 # 2 otázky na framework, funkčná kontrola
python3 skripty/spusti_merania.py --mode benchmark --reps 3 --sample data/vzorky/finqa_200.json
git add vysledky analyza_out && git commit -m "beh: <platforma> <dataset>" && git push
```

- Finálne merania majú 3 opakovania.
- BookSQL: `--dataset booksql --sample data/vzorky/booksql_200.json --sql-now 2023-04-26` (príprava dát v
  [docs/dataset_booksql.md](docs/dataset_booksql.md)).
- Iný model alebo podmnožina frameworkov: `--config config/frameworks_mac_qwen.json`, `--frameworks llama.cpp,ollama`.
- `--dry-run` len vypíše plán; `--verbose` vypisuje každú otázku; `--resume vysledky/seria_<…>` dokončí prerušenú sériu.
- Na Macu treba napájanie a otvorené veko (spúšťač zabráni uspatiu), energia si vypýta sudo.
  Na serveri pred meraním spustiť Ollamu na porte 11435 pripnutú na GPU 0 ([docs/navod_server.md](docs/navod_server.md)).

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
python3 skripty/grafy.py analyza_out/seria_*                          # grafy do analyza_out/grafy/
python3 skripty/zhoda_odpovedi.py analyza_out/seria_<…> --matica       # zhoda odpovedí medzi behmi
python3 -m unittest discover -s tests
```

`spusti_merania.py` spustí analýzu série automaticky. Primárne skóre je striktné, normalizované sa uvádza vedľa.
Opakovania sa párujú podľa hashu meraného kódu (`script_version.code_sha256`), konfigurácie a nastavení, nie podľa
git commitu. Metriky (tok/s, TTFT, čas a energia na správnu odpoveď, pamäť) a ich obmedzenia:
[docs/metodika_merania.md](docs/metodika_merania.md).

Známe obmedzenia: MLX-LM a vLLM používajú iné váhy než GGUF (MLX 4-bit; vLLM BF16, FP8 alebo AWQ podľa modelu); energia na Macu a na serveri
má inú hranicu merania; pamäť na Macu (unified memory) nemá spoľahlivú procesovú metriku.

## Dáta a licencie

- FinQA (Chen et al., 2021): licencia MIT, [data/finqa/LICENSE](data/finqa/LICENSE).
- BookSQL (Kumar et al., 2024), <https://huggingface.co/datasets/Exploration-Lab/BookSQL>: licencia
  [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), iba nekomerčné použitie.
  Databáza a súbor otázok nie sú súčasťou repozitára. Priečinky `vysledky/` a `analyza_out/` obsahujú
  referenčné SQL dotazy 200 vybraných otázok z validačnej časti a zdieľajú sa pod rovnakou licenciou.
- Licencia MIT v súbore `LICENSE` sa vzťahuje iba na zdrojový kód, nie na dáta z datasetov.

## Použitie umelej inteligencie

Pri tvorbe kódu, testov a dokumentácie bol použitý nástroj Claude Code (Anthropic).
Podrobnosti sú uvedené v bakalárskej práci.