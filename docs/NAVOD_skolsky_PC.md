# Návod: experimenty na školskom PC

## Aký je to stroj (zistené z behov 26.–27. 11. 2026)

| | Hodnota |
|---|---|
| Hostname | `csi-compute-1` (zdieľaný výpočtový server, prístup cez SSH) |
| OS | Ubuntu 24.04 (glibc 2.39), kernel 6.17 |
| CPU | AMD Ryzen Threadripper PRO 7965WX, 24 jadier |
| RAM | 251 GB |
| GPU | **2× NVIDIA GeForce RTX 4090, 24 GB** (nie RTX 5080), ovládač 580.159.03, CUDA 13.0. Meriame **len GPU 0** (UUID `GPU-5b95655b-4584-62f0-86a4-8840e0196959`) |
| Repozitár | `/home/mbalabanov/BP`, konfigurácia `config/frameworks_linux.json` |
| Ollama | vlastná inštancia na porte **11435**, od 12. 12. 2026 pevná verzia **0.40.4** (ako Mac) v `~/.local/share/bp-ollama/ollama-0.40.4`; séria z 27. 11. bežala na snap 0.40.2 |
| llama.cpp | `~/llama.cpp`, build **10964** (ako Mac), CUDA 12.8 z `~/cuda-12.8`, sm_89 |
| vLLM | `~/BP/.venv-vllm`, **0.35.0**, torch 2.14.0+cu130 |

**Neplatí pre meranie:** systémová `/usr/bin/ollama` (0.13.5, nepozná Gemma 4), snap Ollama
(`/snap/ollama/…`, sama sa aktualizuje) a cudzia služba na porte 11434.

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
2. ~~Nainštalovať **llama.cpp s CUDA** a **vLLM** na PC~~ – hotové 12. 12. 2026 (Krok 0, 3, 3b),
   ručný test všetkých troch frameworkov na GPU 0 prešiel. Chýba len aktuálny kód z Macu (`git pull`).
3. Spustiť párový benchmark llama.cpp + Ollama + vLLM (rovnaká vzorka, rotácia frameworkov).
4. Neskôr: ďalšie modely (Qwen3.5-9B, veľké modely a MoE len na PC), BookSQL, súbežnosť.

---

## Krok 0 – jednorazové nastavenie shellu a Ollamy (hotové 12. 12. 2026)

V `~/.bashrc` (poradie v PATH je dôležité – naša Ollama pred systémovou):

```bash
export PATH="$HOME/llama.cpp/build/bin:$PATH"
export PATH="$HOME/.local/share/bp-ollama/ollama-0.40.4/bin:$PATH"
export OLLAMA_HOST=127.0.0.1:11435
export OLLAMA_MODELS=$HOME/.local/share/bp-ollama/models
```

- `OLLAMA_HOST` → každý príkaz `ollama` (aj `version_cmd`/`stop_cmd` v konfigurácii) ide na
  našu inštanciu, nie na cudziu službu na 11434.
- `OLLAMA_MODELS` → skript nájde GGUF a uloží jeho hash do `run.json`.
- **Nepridávať** `~/cuda-12.8/bin` do PATH natrvalo: vLLM má vlastnú CUDA 13 a mohol by
  chytiť nvcc 12.8. CUDA 12.8 treba len pri kompilácii llama.cpp.

Spúšťač Ollamy `~/bp_ollama.sh` (rovnaké premenné ako v sérii z 27. 11.):

```bash
#!/bin/bash
exec env OLLAMA_HOST=127.0.0.1:11435 OLLAMA_MODELS=$HOME/.local/share/bp-ollama/models \
  CUDA_VISIBLE_DEVICES=GPU-5b95655b-4584-62f0-86a4-8840e0196959 \
  OLLAMA_VULKAN=false OLLAMA_NUM_PARALLEL=1 \
  $HOME/.local/share/bp-ollama/ollama-0.40.4/bin/ollama serve
```

- `CUDA_VISIBLE_DEVICES=<UUID GPU 0>` – len meraná karta; `OLLAMA_NUM_PARALLEL=1` – jeden
  slot ako llama.cpp; `OLLAMA_VULKAN=false` – nepoužiť Vulkan namiesto CUDA.
- Ollama na PC **nie je služba** – po reštarte servera nebeží. Ak ju zabudneš spustiť,
  launcher ju spustí sám, ale **bez pripnutia na GPU 0** a bez `NUM_PARALLEL=1` → vždy ju
  spusti cez `~/bp_ollama.sh` vopred.
- Ollama 0.40.4 bola stiahnutá z GitHub vydania (`ollama-linux-amd64.tar.zst` alebo `.tgz`)
  a rozbalená do `~/.local/share/bp-ollama/ollama-0.40.4`. Prvá požiadavka po inštalácii
  trvala 44 s (jednorazová príprava CUDA), ďalšie načítanie 2,4 s.

## Krok 1 – pred každým meraním na zdieľanom serveri

```bash
ssh <tvoj-login>@csi-compute-1
cd ~/BP && git pull
nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv
```

- Server má **dve** RTX 4090. Monitoring číta vždy NVML zariadenie s indexom 0, preto
  všetky frameworky bežia pripnuté na GPU 0 (`CUDA_DEVICE_ORDER=PCI_BUS_ID
  CUDA_VISIBLE_DEVICES=0` v konfigurácii, UUID v `~/bp_ollama.sh`). GPU 0 musí byť prázdna
  (~15 MiB). Ak na **GPU 1** počíta iný používateľ, meranie je možné, ale zdieľa CPU,
  PCIe a napájanie – zapísať si to.
- Spustiť Ollamu v samostatnom okne tmuxu: `~/bp_ollama.sh`.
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
~/bin/micromamba create -y -p ~/cuda-12.8 -c nvidia/label/cuda-12.8.1 -c conda-forge cuda-toolkit
export CUDA_HOME=$HOME/cuda-12.8 && export PATH=$CUDA_HOME/bin:$PATH
nvcc --version      # musí ukázať release 12.8
```

(Ovládač 580 podporuje CUDA do 13.0, toolkit 12.8 je v poriadku. **Kanál `conda-forge` je
nutný** – bez neho micromamba hlási `libgcc-ng ... does not exist`. Stiahne ~2 GB.)

```bash
git clone https://github.com/ggml-org/llama.cpp ~/llama.cpp
cd ~/llama.cpp
git checkout b10964     # rovnaký build ako na Macu; ak sa neskompiluje, novší a zapísať
cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=89 -DCUDAToolkit_ROOT=$HOME/cuda-12.8 \
  -DCMAKE_CUDA_COMPILER=$HOME/cuda-12.8/bin/nvcc -DCMAKE_BUILD_TYPE=Release   # 89 = RTX 4090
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

**Overené 12. 12. 2026:** build 10964 (commit b29c606e2) s CUDA 12.8, gcc 13.3, OpenSSL
(funguje `-hf`); cuBLAS/cudart sa načítajú z `~/cuda-12.8/lib` bez `LD_LIBRARY_PATH`.
GGUF sa stiahol do `~/.cache/huggingface/hub`, sha256 `85a896a0…` = Mac. Test: 391,
bez reasoningu, GPU 0 = 4 999 MiB, GPU 1 nedotknutá, po Ctrl+C VRAM 15 MiB a port voľný.

## Krok 3b – vLLM (vlastný venv, bez sudo)

vLLM je CUDA engine. Nepoužíva GGUF, ale originálne **BF16 váhy** z Hugging Face
(`google/gemma-4-E4B-it`, 16 GB, licencia Apache 2.0, bez prihlásenia). Váhy sú teda
iné ako Q4_K_M v llama.cpp/Ollame, čo treba v práci uviesť ako obmedzenie (ako pri MLX).

```bash
cd ~/BP
python3 -m venv .venv-vllm
.venv-vllm/bin/pip install -U vllm
.venv-vllm/bin/vllm download-kernels                  # predkompilované jadrá FlashInfer
.venv-vllm/bin/vllm --version                         # bez varovania „FlashInfer kernels are disabled“
.venv-vllm/bin/hf download google/gemma-4-E4B-it      # stiahnuť vopred
```

Inštalovať v okne/shelli **bez** `~/cuda-12.8/bin` v PATH. Balík `flashinfer-cubin` pre
FlashInfer 0.7.6 na PyPI nie je – preto `vllm download-kernels`.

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

**Overené 12. 12. 2026** (vLLM 0.35.0, torch 2.14.0+cu130):
- 391, `reasoning: null`, `reasoning_tokens: 0`; GPU 0 = 20 051 MiB, GPU 1 nedotknutá;
  po Ctrl+C VRAM 15 MiB, žiadny `vllm`/`EngineCore` proces, port 8010 voľný.
- Váhy 14,5 GiB; init enginu 32,9 s (kompilácia 15,9 s, uložená v `~/.cache/vllm` →
  ďalšie štarty rýchlejšie; zmena parametrov servera cache zneplatní).
- **Attention backend TRITON_ATTN**: Gemma 4 má rôzne head dim (256/512), FA4 nejde, vLLM
  to vynúti sám. FlashInfer sa používa len na sampling. Do metodiky ako predvolené správanie.
- KV cache 4,29 GiB = 127 505 tokenov, max. súbežnosť pri 16k kontexte 7,78×.
- Test `enable_thinking: true` dal na jednoduchú otázku tiež 4 tokeny → prepínač nebol
  preukázaný. V rýchlom teste kontrolovať `reasoning_tokens = 0` a počty výstupných
  tokenov porovnateľné s llama.cpp.

## Krok 4 – rýchla kontrola llama.cpp + Ollama + vLLM

```bash
cd ~/BP
.venv/bin/python skripty/spusti_merania.py --mode quick --config config/frameworks_linux.json --frameworks llama.cpp,ollama,vllm --dry-run
.venv/bin/python skripty/spusti_merania.py --mode quick --config config/frameworks_linux.json --frameworks llama.cpp,ollama,vllm
```

Pred spustením musí bežať Ollama (`~/bp_ollama.sh` v inom okne tmuxu).
Na Linuxe je od 13. 12. predvolená konfigurácia `config/frameworks_linux.json` (`--config` netreba,
neškodí). Pri vLLM pridať `--frameworks llama.cpp,ollama,vllm` (predvolene sa na Linuxe merajú len
llama.cpp a Ollama). Skontrolovať:

- [ ] všetky frameworky 2/2 striktne, `reasoning_chars = 0` (pri vLLM aj rozumný počet
      výstupných tokenov – thinking sa môže skryť namiesto vypnutia),
- [ ] úplné pokrytie energie, zdroj NVML, žiadne chyby senzorov,
- [ ] „ukončenie a uvoľnenie modelu overené“ po každom behu,
- [ ] po behu llama.cpp je port 8080 voľný a VRAM na GPU 0 klesne späť.
- [ ] v `monitor.csv` sú vyplnené `proc_gpu_mem_mb` (VRAM procesu servera) a `gpu_energy_j`
      (počítadlo energie); v súhrne `pamat_modelu_metoda = vram_procesu` a
      `energia_metoda = nvml_pocitadlo`. Ak `proc_gpu_mem_mb` ostane prázdne, ovládač
      nehlási VRAM po procesoch – pošli mi to.

Hlavné metriky porovnania sú rýchlosť generovania (tok/s), pamäť modelu (VRAM procesov
servera; RAM hosta = RSS sa uvádza zvlášť a nesčítava sa) a energia (v rámci platformy, aj nad kľudovým stavom). Pred štartom každého
servera sa 5 s meria kľudový stav (`--idle_baseline`), preto je každý beh o 5 s dlhší.

Výstup pošli sem, skontrolujem ho.

## Krok 5 – párový benchmark (llama.cpp + Ollama + vLLM)

```bash
.venv/bin/python skripty/spusti_merania.py --mode benchmark --config config/frameworks_linux.json \
  --frameworks llama.cpp,ollama,vllm --sample data/vzorky/finqa_200.json --reps 2
```

**Pravidlo (12. 12. 2026): každý test aspoň 2 opakovania; ak sa výsledky opakovaní líšia, doplniť 3.**

Rovnaké nastavenie ako porovnanie na Macu (`analyza_out/porovnanie_mac_200`): pevná vzorka
**200 otázok** `data/vzorky/finqa_200.json` (prvých 100 = pôvodná vzorka), **2 opakovania**
(séria `seria_2026-12-12_155336_c3327f` mala len 1 → zopakovať s `--reps 2`).
`--n 100` v pláne launchera sa pri `--sample` ignoruje – meria sa celá vzorka.
200 otázok × 3 frameworky × 2 opakovania = 1 200 požiadaviek, pri ~2 s na otázku zhruba 1–1,5 h
vrátane štartov. Existujúca Ollama séria z 27. 11. (snap 0.40.2, 100 otázok × 3) ostáva
ako samostatný doplnkový beh.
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
