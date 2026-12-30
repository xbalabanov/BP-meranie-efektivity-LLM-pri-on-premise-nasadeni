# Meranie efektivity LLM pri on-premise nasadení

Skripty a výsledky k bakalárskej práci *Analýza efektivity veľkých jazykových modelov pri on-premise nasadení*
(FIIT STU, 2027). Ten istý test (FinQA alebo BookSQL) sa spustí postupne na viacerých inferenčných
frameworkoch a meria sa čas, energia, pamäť a presnosť.

| | MacBook Pro | Školský server |
|---|---|---|
| Hardvér | Apple M5, 16 GB unified memory | NVIDIA RTX 4090 24 GB (meria sa GPU 0), Threadripper PRO 7965WX |
| Frameworky | llama.cpp b10964, Ollama 0.34.2, LM Studio, MLX-LM 0.32.2 | llama.cpp b10964, Ollama 0.40.4, vLLM 0.35.0 |
| Energia | `powermetrics` (CPU+GPU+ANE, sudo) | NVML (len GPU) |
| Konfigurácia | `config/frameworks_mac*.json` | `config/frameworks_linux*.json` |

Prehľad finálnych sérií a ich výsledkov: [vysledky/PREHLAD.md](vysledky/PREHLAD.md).

## Štruktúra

```
skripty/
  spusti_merania.py     séria meraní: quick / benchmark, kontrola prostredia, analýza na konci
  compare_frameworks.py behy frameworkov a ich opakovania
  meranie/              klienti, senzory, spúšťanie a zastavenie serverov, metadáta behu
  datasety/             FinQA a BookSQL: prompt, skórovanie, načítanie vzoriek
  analyza.py            súhrn, audit odpovedí, opakovania, kategórie (len z uložených dát)
  grafy.py              šesť grafov do práce (PDF, PNG a hodnoty.csv)
  zhoda_odpovedi.py     zhoda odpovedí dvoch behov a McNemarov test
  rozsir_vzorku.py      pevné vzorky v data/vzorky/
config/                 nastavenia frameworkov, jeden súbor na počítač a model
data/finqa/             testovacia časť FinQA
data/vzorky/            pevné vzorky otázok (finqa_200, booksql_200)
vysledky/               série meraní; priečinok behu = run.json, requests.jsonl, monitor.csv, server.log
analyza_out/            výstupy analýzy podľa sérií (dajú sa znova vytvoriť)
docs/                   metodika merania, príprava BookSQL, návod pre server
tests/                  testy bez skutočných modelov
```

## Inštalácia

```bash
git clone https://github.com/xbalabanov/BP-meranie-efektivity-LLM-pri-on-premise-nasadeni.git
cd BP-meranie-efektivity-LLM-pri-on-premise-nasadeni
python3 -m venv .venv
source .venv/bin/activate
pip install psutil matplotlib
pip install mlx-lm==0.32.2        # iba Mac
pip install nvidia-ml-py          # iba NVIDIA
```

- `psutil` je potrebný na meranie, `nvidia-ml-py` (modul `pynvml`) na meranie GPU NVIDIA a `matplotlib` na grafy.
  Ostatné časti používajú štandardnú knižnicu Pythonu.
- llama.cpp, Ollamu, LM Studio a vLLM treba nainštalovať zvlášť. Modely treba stiahnuť pred meraním.
- Databáza BookSQL nie je súčasťou repozitára, postup je v [docs/dataset_booksql.md](docs/dataset_booksql.md).
- Nastavenie servera s NVIDIA: [docs/navod_server.md](docs/navod_server.md).

## Meranie

```bash
# iba plán, modely sa nespúšťajú
python3 skripty/spusti_merania.py --mode quick --dry-run

# funkčná kontrola, 2 otázky na framework
python3 skripty/spusti_merania.py --mode quick

# FinQA, 200 otázok, 3 opakovania
python3 skripty/spusti_merania.py --mode benchmark --reps 3 --sample data/vzorky/finqa_200.json

# BookSQL, 200 otázok, 3 opakovania
python3 skripty/spusti_merania.py --mode benchmark --reps 3 --dataset booksql \
  --sample data/vzorky/booksql_200.json --sql-now 2023-04-26
```

- Predvolená konfigurácia sa vyberie podľa operačného systému a používa model Gemma 4 E4B.
  Iný model: napríklad `--config config/frameworks_mac_qwen.json`.
- Výber frameworkov: `--frameworks llama.cpp,ollama`. Na serveri sa vLLM predvolene nemeria,
  treba ho pridať: `--frameworks llama.cpp,ollama,vllm`.
- `--verbose` vypisuje každú otázku. `--resume vysledky/seria_<…>` zopakuje prerušenú sériu od začiatku
  s pôvodnými nastaveniami.
- Mac musí byť pripojený k napájaniu a mať otvorené veko. Meranie energie si vypýta heslo pre `sudo`.
- Na serveri treba pred meraním spustiť Ollamu na porte 11435 pripnutú na GPU 0.

Frameworky bežia **postupne**, v pamäti je vždy iba jeden model. Pri každom behu sa model načíta, prebehne
warm-up mimo vzorky, odmerajú sa otázky a model sa uvoľní. Servery sa spúšťajú pre každý beh zvlášť,
iba služba Ollama môže bežať počas celej série. Ďalší beh začne až po overení, že je model z pamäte
uvoľnený, inak sa séria zastaví. Už bežiaci server llama.cpp alebo MLX-LM treba pred meraním ukončiť.

## Zopakovanie merania na inom počítači

Kód je rovnaký pre všetky počítače. Súbory v `config/` popisujú konkrétne zariadenie, preto v nich treba skontrolovať:

- `model_file` (iba LM Studio): celá cesta k súboru GGUF, bez skratky `~`. Slúži na výpočet hashu modelu.
- `base_url` a `start_cmd`: porty a príkazy na spustenie serverov.
- `model`: názov modelu, ako ho pozná daný framework.

Či sa použil rovnaký model, dáta a kód, ukážu hashe uložené v `run.json` každého behu.
Presnosť by mala vyjsť podobne, časy a energia závisia od hardvéru a verzií frameworkov.

## Analýza

```bash
python3 skripty/analyza.py --input vysledky/seria_<…>/behy --out analyza_out/seria_<…>
python3 skripty/grafy.py analyza_out/seria_*                          # grafy do analyza_out/grafy/
python3 skripty/zhoda_odpovedi.py analyza_out/seria_<…> --matica      # zhoda odpovedí medzi behmi
python3 -m unittest discover -s tests                                 # testy
```

`spusti_merania.py` spustí analýzu série automaticky. Primárne skóre je striktné, normalizované sa uvádza vedľa.
Opakovania sa párujú podľa hashu meraného kódu, konfigurácie a nastavení. Metriky a ich výpočet:
[docs/metodika_merania.md](docs/metodika_merania.md).

## Obmedzenia

- llama.cpp, Ollama a LM Studio používajú GGUF Q4_K_M. MLX-LM (MLX 4-bit) a vLLM (BF16, FP8 alebo AWQ podľa
  modelu) používajú iné váhy, preto nejde iba o porovnanie frameworkov.
- Energia na Macu (CPU+GPU+ANE) a na serveri (iba GPU) má inú hranicu merania.
- Pamäť modelu sa na Macu odhaduje z pamäte celého systému nad kľudovým stavom.
- Skóre BookSQL je lokálna presnosť vykonania na filtrovanej vzorke, nie oficiálne skóre datasetu.

## Dáta a licencie

- FinQA (Chen et al., 2021), <https://github.com/czyssrs/FinQA>: licencia MIT, [data/finqa/LICENSE](data/finqa/LICENSE).
- BookSQL (Kumar et al., 2024), <https://huggingface.co/datasets/Exploration-Lab/BookSQL>: licencia
  [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), iba nekomerčné použitie.
  Databáza a súbor otázok nie sú súčasťou repozitára. Priečinky `vysledky/` a `analyza_out/` obsahujú
  referenčné SQL dotazy 200 vybraných otázok z validačnej časti a zdieľajú sa pod rovnakou licenciou.
- Licencia MIT v súbore [LICENSE](LICENSE) sa vzťahuje iba na zdrojový kód, nie na dáta z datasetov.

## Použitie umelej inteligencie

Pri tvorbe kódu, testov a dokumentácie bol použitý nástroj Claude Code (Anthropic).
Podrobnosti sú uvedené v bakalárskej práci.