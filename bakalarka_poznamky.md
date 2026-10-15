# Bakalárska práca – poznámky ku konzultácii

## Téma

**Analýza efektivity veľkých jazykových modelov pri on-premise nasadení**

Cieľ: porovnať výkon a nároky na systémové zdroje (CPU, GPU, RAM, úložisko) vybraných LLM na lokálnom hardvéri v praktickom aplikačnom scenári. Zadanie ďalej vyžaduje teóriu (transformer), výber modelov (LLaMA, Mistral, GPT varianty, DeepSeek, Qwen), návrh metodiky, testovacie prostredie, experimenty, porovnanie s deklarovanými parametrami a literatúrou a odporúčania pre výber modelu.

## Stav

- [x] hardvér zabezpečený (2 platformy – viď sekcia Hardvér)
- [x] prvá konzultácia prebehla *(doplniť závery)*
- smerovanie: **finančný sektor** (autor pracuje ako finančný poradca)

---

## Hardvér

| | Školský PC | Osobný MacBook Pro |
|---|---|---|
| GPU / čip | NVIDIA RTX 5080 *(overiť cez nvidia-smi)* | Apple M5 (10-core CPU, 10-core GPU) |
| Pamäť pre model | 16 GB GDDR7 VRAM (dedikovaná) | 16 GB zjednotená, zdieľaná s macOS → reálne ~8 GB |
| Priepustnosť pamäte | ~960 GB/s | 153 GB/s |
| Backend | CUDA | Metal (MLX voliteľne) |
| Spotreba | vysoká (stovky W) | nízka |
| Monitorovanie | pynvml | powermetrics (sudo) |

**Nová výskumná otázka:** Pracovná stanica s dedikovanou GPU vs. notebook s Apple Silicon pri rovnakej kapacite pamäte (16 GB) – rýchlosť vs. energia na odpoveď. Priamo napĺňa „odporúčania podľa hardvéru“.

**Overiť na školskom PC:** model GPU a ovládač, veľkosť systémovej RAM, OS, práva na inštaláciu, možnosť nechať experimenty bežať dlhšie (cez noc), či stroj počas merania nepoužívajú iní.

---

## Rámec práce (pracovný návrh)

Jadrom práce je **efektivita modelov**, finančný scenár je testovacia úloha – nerozširovať smerom k finančnej analýze.

**Pracovný názov:** Porovnanie efektivity lokálne nasadených LLM pri spracovaní finančných dát

**Motivácia on-premise:** klientske dáta vo finančnom sektore – GDPR, MiFID II, mlčanlivosť → problém posielať ich do cloudu. Prax autora umožňuje posúdiť reálnu použiteľnosť.

**Zvažované rámce:**
1. Asistent pre prácu s finančnými dokumentmi (FinQA, TAT-QA) – dlhé vstupy
2. Dotazovanie finančnej databázy v prirodzenom jazyku (BookSQL) – krátke, štruktúrované vstupy
3. **Kombinácia 1 + 2 ako dve typické záťaže finančnej inštitúcie (preferované)**

**Výskumné otázky (návrh):**
- Ktoré modely bežia na dostupnom hardvéri s prijateľnou odozvou?
- Ako kvantizácia ovplyvňuje rýchlosť, pamäť a presnosť?
- Ako sa mení výkon s dĺžkou vstupu (SQL vs. dokumenty)?
- Kde je kompromis medzi nárokmi na zdroje a kvalitou?
- Zodpovedajú namerané hodnoty deklarovaným a publikovaným?

**Obmedzenie:** datasety sú v angličtine (možné rozšírenie: malá vlastná slovenská sada – zatiaľ nie).

---

## Otázky na vedúceho

1. Súhlas so zmenou scenára na finančný sektor (zadanie uvádza „napr. analýza bezpečnostných logov“)?
2. Súhlas s kombináciou dvoch úloh (BookSQL + FinQA/TAT-QA)?
3. Stačí merať presnosť výstupu popri výkone, alebo sa sústrediť len na zdroje?

---

## Datasety

### 1. Text-to-SQL nad účtovnou databázou: BookSQL
- 100 000 dvojíc otázka – SQL, účtovné databázy s 1 miliónom záznamov
- otázky navrhnuté s finančnými odborníkmi, vnorené dotazy, časové filtre
- delenie podľa náročnosti: ľahké / stredné / ťažké
- scenár: otázka v prirodzenom jazyku nad firemnými dátami, ktoré nesmú ísť do cloudu
- objektívne hodnotenie: spustenie dotazu a porovnanie výsledku
- článok NAACL 2024 (modely trénované na Spider dosahujú slabé výsledky)
- **overiť licenciu a prístup k dátam**

### 2. Numerické uvažovanie nad výkazmi: FinQA a TAT-QA
- otázky nad finančnými správami, tabuľkami a textom
- FinQA obsahuje aj anotovaný viackrokový výpočtový „program“ → model môže generovať výpočet/kód, ktorý sa spustí
- dlhšie vstupy (tabuľky + text) → vhodné na meranie nárokov na pamäť

**Vyradené / záložné:** bezpečnostné logy (AIT-LDS v2.0, CAM-LDS, OTRF), CTIBench, XBRL úlohy (FiNER-139, FinLoRA).

---

## Frameworky (návrh) – cieľ: porovnať frameworky aj modely

Rozlišovať **enginy** (počítajú model: llama.cpp, MLX, vLLM, SGLang, TensorRT-LLM) a **nadstavby** (Ollama, LM Studio – používajú engine vnútri). Ollama vs. llama.cpp = réžia nadstavby.

| Framework | Typ | M5 | RTX 5080 | Poznámka |
|---|---|---|---|---|
| llama.cpp | engine | ✅ Metal | ✅ CUDA | GGUF, spoločný základ pre obe platformy |
| Ollama | nadstavba | ✅ | ✅ | overiť backend na Macu (llama.cpp / MLX) |
| MLX-LM | engine | ✅ | ❌ | natívny Apple |
| LM Studio | nadstavba | ✅ | ✅ | GUI, skôr nie |
| vLLM | engine | ❌ | ✅ Linux/WSL2 | CUDA 12.8+, FP4 na Blackwell, súbežnosť |
| SGLang | engine | ❌ | ✅ Linux | rozšírenie |
| TensorRT-LLM | engine | ❌ | ✅ | rozšírenie, náročné nastavenie |
| HF Transformers | knižnica | ⚠️ | ✅ | neoptimalizovaný referenčný bod |

**Vylúčené:** HF TGI – režim údržby od 12/2025, repozitár archivovaný 3/2026 (HF sám odporúča vLLM/SGLang/llama.cpp/MLX).

**Jadro:** llama.cpp, Ollama, MLX-LM, vLLM (+ voliteľne HF Transformers). Rozšírenie: SGLang, TensorRT-LLM.

**Pozor:**
- rôzne formáty kvantizácie (GGUF / MLX / AWQ, GPTQ, FP8, FP4) → rovnaký model, porovnateľná bitová šírka (napr. 4-bit), uviesť ako obmedzenie
- vLLM vyniká pri súbežnosti → test s 1 / 4 / 8 súbežnými požiadavkami
- **OS školského PC rozhoduje** (vLLM, SGLang = Linux, príp. WSL2)
- jednotný skript cez OpenAI-kompatibilné API, TTFT merať na strane klienta cez streaming

**Ekosystém nástrojov – 3 vrstvy (do teoretickej časti):**
1. **Inferenčný engine** – počíta model, určuje výkon: llama.cpp, MLX-LM, vLLM (SGLang, TensorRT-LLM)
2. **Server / správa modelov** – API, sťahovanie modelov: Ollama, LocalAI, LM Studio (server)
3. **Používateľské rozhranie** – chat pre ľudí: Jan, GPT4All, Msty, Atomic Chat, AnythingLLM, Open WebUI (len UI nad API)

Aplikácie z vrstiev 2–3 používajú vnútri llama.cpp / MLX → merať **enginy**, nie aplikácie. Réžiu vyšších vrstiev ukáže Ollama vs. llama.cpp (voliteľne LM Studio cez OpenAI-kompatibilné API). V odporúčaniach pre firmy: kombinácia engine/server + UI (napr. vLLM alebo Ollama + Open WebUI pre viac používateľov). Nástroje s RAG (GPT4All, AnythingLLM) – mimo rozsahu.

**Monitorovanie:** pynvml (NVIDIA), powermetrics (Mac), psutil. Vyhodnotenie: SQLite (BookSQL), pandas + matplotlib.

**Literatúra:** arXiv 2601.09527 – inferencia na RTX 5060 Ti / 5070 Ti / 5090, Qwen3-8B, Gemma3-12B/27B, GPT-OSS-20B, 79 konfigurácií, vLLM, energia, zameranie na malé a stredné firmy → porovnanie s literatúrou.

## Modely (kandidáti pre 16 GB, stav 09/2026 – overiť a zafixovať)

Výber pokrýva **veľkosť**, **architektúru** (dense vs. MoE) a **rodinu**.

| Skupina | Modely | RTX 5080 | M5 16 GB |
|---|---|---|---|
| Malé (3–8B) | Gemma 4 E4B, Llama 3.1 8B, Ministral 3 8B | ✅ aj Q8 | ✅ |
| Stredné (12–14B) | Gemma 4 12B, Ministral 3 14B | ✅ Q4–Q8 | ⚠️ len Q4 |
| MoE (~20–26B) | gpt-oss-20b, Gemma 4 26B A4B | ✅ / na hrane | ❌ |
| Nad limitom VRAM | Gemma 4 31B alebo Qwen3.6-27B (Q4) | ⚠️ čiastočne v RAM | ❌ |

**Experiment „nad limitom VRAM“:** llama.cpp presunie časť modelu do RAM (pri MoE len experts) → ako prudko klesne výkon, je MoE s presunom použiteľný?

Hranice sú orientačné (závisia od kvantizácie a KV cache).

Zistenie do analýzy stavu: vlajkové otvorené modely (Mistral Small 4 = 119B MoE, DeepSeek V4, Kimi, GLM) sú mimo dosahu bežného on-premise hardvéru.

## Metodika testovania (návrh)

**Faktory:** platforma (RTX 5080 / M5), framework, model, kvantizácia (Q4_K_M, Q8_0, FP16), úloha (BookSQL/FinQA), dĺžka vstupu, voliteľne súbežnosť (1/4/8)

**Fixné:** verzia nástroja, kontextové okno, teplota 0, max. tokeny, prompty, počet opakovaní

**Pozor – režim „thinking“:** vypnúť pri všetkých, alebo zaradiť ako samostatný faktor (presnosť vs. cena).

**Priebeh merania (model × kvantizácia):**
1. čas načítania modelu + veľkosť na disku
2. zahrievacie behy (nezapočítavajú sa)
3. spustenie monitorovania → spracovanie testovacej sady
4. na požiadavku: TTFT, rýchlosť promptu, tokeny/s, celkový čas, odpoveď
5. súhrn: max. VRAM/RAM, priem. vyťaženie, energia (J/odpoveď)
6. výkon min. 3× opakovať (priemer ± smerodajná odchýlka)

**Kvalita:** execution accuracy (BookSQL), číselná zhoda s toleranciou (FinQA), podiel odpovedí v zlom formáte

**Výstupy:** grafy presnosť vs. VRAM, presnosť vs. tokeny/s → odporúčania podľa hardvéru a úlohy

---

## Pilotný test (MacBook M5 16 GB, Ollama, gemma4:e4b, FinQA 10 otázok)

**Nastavenie:** prompt „iba číslo“, think off, teplota 0, num_ctx 8192

| Metrika | Hodnota |
|---|---|
| Spracovanie promptu | ~427 tok/s |
| Generovanie | ~47 tok/s |
| Vstup na otázku | 710–1 513 tok |
| Čas na otázku | 1,8–3,8 s |
| Presnosť | 10 % (1/10 po oprave kontroly; pôvodne hlásených 20 %) |

**Zistenia:**
- Pri úlohách nad dokumentmi **dominuje spracovanie vstupu** (~2,3 s z ~2,5 s), nie generovanie → dôležité pre porovnanie Mac vs. RTX 5080 (prompt = výpočtový výkon, generovanie = priepustnosť pamäte).
- Rýchlosť generovania z krátkych výstupov je skreslená (odpoveď „no“ → 73 tok/s) → **počítať ako súčet tokenov / súčet času**, príp. merať samostatne s dlhším výstupom.
- Bez priestoru na výpočet model **vyberá čísla z tabuľky namiesto počítania** → malé modely bez uvažovania na FinQA zlyhávajú.
- Kontrola správnosti musí byť čisto relatívna (absolútna tolerancia 0,01 bola pri malých číslach príliš benevolentná).
- Metodické rozhodnutie: prompt „iba odpoveď“ vs. „cot“ vs. think on → trade-off presnosť × čas × tokeny.

### Pilot 2: porovnanie režimov (rovnakých 10 otázok)

| Variant | Presnosť | Čas/otázku | Výst. tokeny | Generovanie | Čas na 1 správnu |
|---|---|---|---|---|---|
| Iba číslo | 10 % | 2,6 s | 55 | 46 tok/s | 26,3 s |
| Výpočet v prompte (cot) | 60 % | 9,7 s | 2 676 | 38 tok/s | 16,2 s |
| Režim uvažovania (think) | 80 % | 11,6 s | 3 362 | 37 tok/s | 14,5 s |

**Zistenia:**
- **Najrýchlejší na otázku ≠ najefektívnejší.** V prepočte na správnu odpoveď je think najefektívnejší → metrika **čas/energia na správnu odpoveď** ako hlavná.
- Spracovanie promptu konštantné (2,40 s); pri think/cot tvorí generovanie 75–77 % času → úzke hrdlo závisí od úlohy a promptovania.
- Generovanie sa s dlhším výstupom spomaľuje (46 → 37 tok/s, rast KV cache) → porovnať s RTX 5080.
- Think > cot (+2 otázky, ~20 % dlhšie), čistejší formát odpovede.
- **n = 10 je na závery málo** (8/10 → 95 % IS ~44–97 %) → finálne 100–200 otázok.
- Manuálna analýza chýb: ot. 4 (vo všetkých variantoch 121,4 – zlé čítanie tabuľky alebo chyba anotácie?), ot. 6 (8,61 vs. 6,757 – iná interpretácia?), ot. 9 cot („1“ namiesto „yes“ – formát). FinQA má známe chyby v anotáciách.

**Návrh pre metodiku:**
- hlavný režim: **think on** (kde model podporuje), variant „iba číslo“ ako referenčný bod réžie vstupu
- zaznamenávať: presnosť, čas/otázku, výstupné tokeny, čas a energiu na správnu odpoveď
- porovnávať aj „dĺžku uvažovania“ medzi modelmi

---

### Pilot 3: qwen2.5-coder:7b (iba číslo, 10 otázok)

| Metrika | gemma4:e4b | qwen2.5-coder:7b |
|---|---|---|
| Presnosť | 10 % | 30 % |
| Spracovanie promptu | 427 tok/s | 275 tok/s |
| Generovanie | 46 tok/s | 35 tok/s |
| Čas na otázku | 2,6 s | 3,9 s |

**Zistenia:**
- Qwen 7B (dense, všetkých 7B na token) ~o tretinu pomalší ako Gemma E4B (~4B efektívnych) → počet počítaných parametrov určuje rýchlosť.
- **Rôzne typy chýb:** Gemma vyberá nesúvisiace čísla z tabuľky, Qwen odhaduje v správnom rádovom rozsahu (13,9 vs. 14,46; 12,0 vs. 11,69).
- Rozdiel 10 vs. 30 % = 2 otázky → nepreukázateľné.
- **Pravidlo pre metodiku: predvolené tagy Ollamy môžu mať rôznu kvantizáciu → vo finálnych testoch používať explicitné tagy (napr. -q4_K_M), overiť cez `ollama show`.** (gemma4:e4b má 9,6 GB – overiť kvantizáciu)
- Qwen2.5-coder (2024, špecializovaný na kód) nie je vhodný na FinQA → do finálneho výberu novší Qwen s uvažovaním.
- **Nápad:** coder modely pri BookSQL (text-to-SQL) – prekoná špecializovaný coder všeobecný model podobnej veľkosti?

**Ďalej:** `ollama show` pre oba modely, qwen2.5-coder s `--prompt cot`.

---

## Princípy návrhu testovacej sady

- úloha so štruktúrovaným výstupom (SQL/JSON) → automatické vyhodnotenie
- rôzne dĺžky vstupu (krátke / stredné / dlhé) → vplyv kontextu na rýchlosť a pamäť
- rôzna náročnosť úloh
- vyvážená, pevne zafixovaná vzorka uložená ako súbor (rovnaká pre všetky modely)
- menšia podmnožina na opakované meranie výkonu, väčšia na presnosť

## Ďalšie kroky

- [ ] doplniť konfiguráciu hardvéru a závery z konzultácie
- [ ] ujasniť rámec práce a výskumné otázky
- [ ] stiahnuť BookSQL a FinQA, prezrieť príklady
- [ ] literatúra: transformer, inferencia (KV cache), kvantizácia (GGUF, GPTQ, AWQ), nástroje (Ollama, llama.cpp, vLLM)
- [ ] overiť parametre školského PC (GPU, RAM, **OS – Linux/WSL2 pre vLLM**, práva, dostupnosť)
- [ ] prepísať skript na OpenAI-kompatibilné API (jeden skript pre všetky frameworky, TTFT cez streaming)
- [ ] prečítať arXiv 2601.09527
- [ ] overiť aktuálne verzie modelov a zafixovať výber
- [x] skúšobné spustenie jedného menšieho modelu (Ollama, gemma4:e4b na M5)
- [x] pilot: porovnať prompt answer / cot / think on
- [ ] prejsť chybné odpovede v CSV (ot. 4, 6, 9)
- [ ] overiť kvantizácie cez `ollama show` (gemma4:e4b, qwen2.5-coder:7b)
- [ ] qwen2.5-coder:7b s `--prompt cot`
- [ ] test monitorovania energie (powermetrics)
- [ ] konzultovať s vedúcim: think on ako hlavný režim + metrika „na správnu odpoveď“
