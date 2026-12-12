# Návod: experimenty na školskom PC

## Aký je to stroj (zistené z behov 26.–27. 11. 2026)

| | Hodnota |
|---|---|
| Hostname | `csi-compute-1` (zdieľaný výpočtový server, prístup cez SSH) |
| OS | Ubuntu 24.04 (glibc 2.39), kernel 6.17 |
| CPU | AMD Ryzen Threadripper PRO 7965WX, 24 jadier |
| RAM | 251 GB |
| GPU | **NVIDIA GeForce RTX 4090, 24 GB** (nie RTX 5080), ovládač 580.159.03, CUDA 13.0 |
| Repozitár | `/home/mbalabanov/BP`, konfigurácia `config/frameworks_linux.json` |
| Ollama | vlastná inštancia na porte **11435**, verzia 0.40.2 (Mac: 0.40.4) |

## Čo je už hotové

- Séria `seria_2026-11-27_125336_9dc14c`: **Ollama, FinQA, rovnaká vzorka 100 otázok ako
  na Macu** (`--sample .../seria_2026-11-10_005425_2ffc40/sample.json`), 3 opakovania.
- Výsledok: 76 % striktne / 77 % normalizovane (rovnako ako Mac), ~2,05 s na správnu
  odpoveď (Mac Ollama ~10,7 s), ~555 J na správnu odpoveď (iba GPU, NVML; Mac 145 J
  CPU+GPU+ANE – **nie je to rovnaká hranica merania**).
- Telemetria NVML funguje: pokojový výkon ~10 W, VRAM 0,5 → 5,6 GB po načítaní,
  medián výkonu ~271 W počas inferencie, bez chýb senzorov.

## Čo ostáva

1. ~~Overiť, že Ollama na PC používa ten istý GGUF ako Mac~~ – overené 7. 12. 2026, zhoda.
2. Nainštalovať **llama.cpp s CUDA** a **vLLM** na PC.
3. Spustiť párový benchmark llama.cpp + Ollama + vLLM (rovnaká vzorka, rotácia frameworkov).
4. Neskôr: ďalšie modely (Qwen3.5-9B, veľké modely a MoE len na PC), BookSQL, súbežnosť.

---

## Krok 1 – pred každým meraním na zdieľanom serveri

```bash
ssh <tvoj-login>@csi-compute-1
cd ~/BP && git pull
nvidia-smi -L    # koľko GPU má server
nvidia-smi
```

- V `nvidia-smi` skontrolovať, že na **GPU 0** nebeží proces iného používateľa a VRAM je
  takmer prázdna. Monitoring číta vždy NVML zariadenie s indexom 0 – model musí bežať
  na GPU 0, inak budú výkon a VRAM z inej karty. (Ak má server viac GPU a chceš použiť
  inú, najprv mi napíš, treba to doplniť do kódu.)
- Pred spustením merania nastaviť, kde má Ollama modely, aby skript uložil hash GGUF
  do `run.json` (inak je `sha256: null`):
  ```bash
  export OLLAMA_MODELS=$HOME/.local/share/bp-ollama/models
  ```
- Meranie spúšťať v **`tmux`**, aby ho neprerušilo odpojenie SSH:
  `tmux new -s meranie` → spustiť príkaz → odpojiť `Ctrl+B`, potom `D` →
  späť `tmux attach -t meranie`.
- Uložiť nastavenia GPU k meraniu:
  ```bash
  mkdir -p lokalne && nvidia-smi -q -d POWER,CLOCK,PERFORMANCE > lokalne/gpu_nastavenia_$(date +%F).txt
  ```

## Krok 2 – overiť GGUF v Ollame

```bash
OLLAMA_HOST=127.0.0.1:11435 ollama show --modelfile hf.co/unsloth/gemma-4-E4B-it-GGUF:Q4_K_M | grep '^FROM'
```

**Overené 7. 12. 2026: zhoda s Macom** (model `85a896a0…`, 4,98 GB, aj projektor
`ddf46c21…`, 0,99 GB). Pri ďalších modeloch postupovať rovnako. Cesta končí `sha256-<hash>`. Na Macu je hash
`85a896a047553e842f25297ee5b031d64ff30147d9c4af17b1e4b394cd1fab87` (4 977 171 584 B).
Ak sa líši, nejde o ten istý súbor – pošli výstup.

Ollama na PC hlási načítaný model ~3,4 GB, na Macu ~5,4 GB – súbory sú rovnaké, ide len
o iné účtovanie pamäte (CUDA vs. Metal, verzia). Na PC brať skutočnú VRAM z NVML.

## Krok 3 – llama.cpp s CUDA (v domovskom priečinku, bez sudo)

```bash
nvcc --version || ls /usr/local/cuda*/bin/nvcc
cmake --version || ~/BP/.venv/bin/pip install cmake
```

**Na `csi-compute-1` `nvcc` nie je (overené 7. 12. 2026)** a hotové Linux binárky
llama.cpp s CUDA neexistujú (len Windows). CUDA Toolkit sa dá nainštalovať do
domovského priečinka bez sudo cez micromamba (oficiálne conda balíky NVIDIA):

```bash
cd ~ && curl -Ls https://micro.mamba.pm/api/micromamba/linux-64/latest | tar -xvj bin/micromamba
~/bin/micromamba create -y -p ~/cuda-12.8 -c nvidia/label/cuda-12.8.1 cuda-toolkit
export CUDA_HOME=$HOME/cuda-12.8 && export PATH=$CUDA_HOME/bin:$PATH
nvcc --version      # musí ukázať release 12.8
```

(Ovládač 580 podporuje CUDA do 13.0, toolkit 12.8 je v poriadku. Ak micromamba zlyhá,
poprosiť správcu o inštaláciu CUDA Toolkitu 12.x – pošli mi výstup.)

```bash
git clone https://github.com/ggml-org/llama.cpp ~/llama.cpp
cd ~/llama.cpp
git checkout b10964     # rovnaký build ako na Macu; ak sa neskompiluje, novší a zapísať
cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=89 -DCUDAToolkit_ROOT=$HOME/cuda-12.8   # 89 = RTX 4090
cmake --build build --config Release -j 16
echo 'export PATH="$HOME/llama.cpp/build/bin:$PATH"' >> ~/.bashrc && source ~/.bashrc
llama-server --version
```

Model stiahnuť **vopred**, aby sa nesťahoval počas merania:

```bash
CUDA_VISIBLE_DEVICES=0 llama-server -hf unsloth/gemma-4-E4B-it-GGUF:Q4_K_M -c 16384 --jinja --reasoning off --port 8080 -ngl 99
```

Počkať na `server is listening`, v logu skontrolovať `offloaded .../... layers to GPU`
(všetky vrstvy), potom **Ctrl+C**. Hash stiahnutého súboru porovnať s Macom:

```bash
find ~/.cache -name '*gemma-4-E4B-it-Q4_K_M*.gguf' -exec sha256sum {} \;
```

`config/frameworks_linux.json` spúšťa llama.cpp s `CUDA_DEVICE_ORDER=PCI_BUS_ID
CUDA_VISIBLE_DEVICES=0`, aby model bežal len na GPU 0 (to isté, ktoré meria NVML).
Bez toho by ho `llama-server` pri viacerých kartách rozdelil na všetky.

## Krok 3b – vLLM (vlastný venv, bez sudo)

vLLM je CUDA engine. Nepoužíva GGUF, ale originálne **BF16 váhy** z Hugging Face
(`google/gemma-4-E4B-it`, 16 GB, licencia Apache 2.0, bez prihlásenia). Váhy sú teda
iné ako Q4_K_M v llama.cpp/Ollame, čo treba v práci uviesť ako obmedzenie (ako pri MLX).

```bash
cd ~/BP
python3 -m venv .venv-vllm
.venv-vllm/bin/pip install -U vllm
.venv-vllm/bin/vllm --version
.venv-vllm/bin/hf download google/gemma-4-E4B-it      # stiahnuť vopred
```

Ručná skúška (v druhom okne `tmux`), potom **Ctrl+C**:

```bash
env CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=0 .venv-vllm/bin/vllm serve google/gemma-4-E4B-it \
  --port 8010 --max-model-len 16384 --gpu-memory-utilization 0.85 \
  --limit-mm-per-prompt '{"image": 0, "audio": 0}' --reasoning-parser gemma4
curl -s localhost:8010/v1/chat/completions -H 'Content-Type: application/json' -d '{"model": "google/gemma-4-E4B-it", "messages": [{"role": "user", "content": "Koľko je 17*23?"}], "max_tokens": 50, "chat_template_kwargs": {"enable_thinking": false}}'
```

- Prvý štart trvá dlhšie (kompilácia, CUDA graphs) – nevadí, štart sa meria oddelene.
- Ak je port 8010 obsadený, zmeniť ho v `config/frameworks_linux.json` (`base_url` aj `--port`).
- Ak vLLM odmietne niektorý parameter (napr. `--limit-mm-per-prompt` s nulou alebo
  `--reasoning-parser gemma4` v staršej verzii), pošli chybu – upravím konfiguráciu.
- vLLM si vopred zaberie 85 % VRAM (~20 GB) na váhy a KV cache. NVML preto neukazuje
  veľkosť modelu – veľkosť váh brať z logu (`Model loading took ... GiB`).

## Krok 4 – rýchla kontrola llama.cpp + Ollama + vLLM

```bash
cd ~/BP
.venv/bin/python skripty/spusti_merania.py --mode quick --config config/frameworks_linux.json --frameworks llama.cpp,ollama,vllm --dry-run
.venv/bin/python skripty/spusti_merania.py --mode quick --config config/frameworks_linux.json --frameworks llama.cpp,ollama,vllm
```

Na Linuxe je predvolená konfigurácia `frameworks_pc.json` → **vždy pridávať
`--config config/frameworks_linux.json`** a pri vLLM aj `--frameworks llama.cpp,ollama,vllm`
(predvolene sa na Linuxe merajú len llama.cpp a Ollama). Skontrolovať:

- [ ] všetky frameworky 2/2 striktne, `reasoning_chars = 0` (pri vLLM aj rozumný počet
      výstupných tokenov – thinking sa môže skryť namiesto vypnutia),
- [ ] úplné pokrytie energie, zdroj NVML, žiadne chyby senzorov,
- [ ] „ukončenie a uvoľnenie modelu overené“ po každom behu,
- [ ] po behu llama.cpp je port 8080 voľný a VRAM na GPU 0 klesne späť.
- [ ] v `monitor.csv` sú vyplnené `proc_gpu_mem_mb` (VRAM procesu servera) a `gpu_energy_j`
      (počítadlo energie); v súhrne `pamat_metoda = rss+vram_procesu` a
      `energia_metoda = nvml_pocitadlo`. Ak `proc_gpu_mem_mb` ostane prázdne, ovládač
      nehlási VRAM po procesoch – pošli mi to.

Hlavné metriky porovnania sú rýchlosť generovania (tok/s), pamäť servera (RSS + VRAM
procesu) a energia (v rámci platformy, aj nad kľudovým stavom). Pred štartom každého
servera sa 5 s meria kľudový stav (`--idle_baseline`), preto je každý beh o 5 s dlhší.

Výstup pošli sem, skontrolujem ho.

## Krok 5 – párový benchmark (llama.cpp + Ollama + vLLM)

```bash
.venv/bin/python skripty/spusti_merania.py --mode benchmark --config config/frameworks_linux.json \
  --frameworks llama.cpp,ollama,vllm --sample vysledky/seria_2026-11-10_005425_2ffc40/sample.json
```

100 otázok × 3 frameworky × 3 opakovania = 900 požiadaviek, pri ~2 s na otázku
približne 1 hodina (vLLM má dlhší štart). Rovnaký súbor `sample.json` zaručí presne tie isté otázky ako
na Macu. Existujúca Ollama séria z 27. 11. ostáva ako samostatný doplnkový beh.
Ak sa meranie preruší: `--resume vysledky/seria_<nova>` (nie nové spustenie).

## Krok 6 – odoslať výsledky

```bash
git add vysledky/seria_<nova>
git commit -m "RTX 4090: FinQA llama.cpp + Ollama + vLLM"
git push
```

## Neskôr – BookSQL na PC

Dáta nie sú v gite (licencia). Stiahnuť ich na PC vlastným HF účtom podľa
`docs/BOOKSQL.md` alebo prekopírovať `data/booksql/raw/` z Macu cez `scp`.
Použiť **rovnaký `--sql-now`** ako na Macu (`2023-04-26`).

## Čo nemiešať pri interpretácii

- Energia na PC = **iba GPU** (NVML), na Macu = CPU+GPU+ANE (powermetrics). Nie je to
  spotreba celého počítača ani rovnaká hranica – v práci uviesť ako obmedzenie.
- Iný backend (CUDA vs. Metal) a mierne iné verzie frameworkov – zapísať do metodiky.
- RTX 4090 má ~1 TB/s priepustnosť pamäte (M5: 153 GB/s) a 24 GB VRAM → najväčší
  rozdiel čakať pri generovaní; väčšie modely (12B, 26B MoE) sa zmestia len na PC.
