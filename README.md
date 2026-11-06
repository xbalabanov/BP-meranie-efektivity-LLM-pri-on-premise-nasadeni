# BP – benchmark LLM frameworkov na FinQA

Testovacie skripty k bakalárskej práci *Analýza efektivity veľkých jazykových modelov pri on-premise nasadení*.
Repozitár synchronizuje testy medzi MacBookom (M5) a školským PC (RTX 5080).

```
skripty/        compare_frameworks.py (porovnanie frameworkov), finqa_test.py (Ollama, zero/few-shot)
config/         frameworks_mac.json (Mac) a frameworks_pc.json (RTX 5080) – vyberie sa automaticky
data/finqa/     FinQA dataset (MIT, github.com/czyssrs/FinQA) – netreba nič sťahovať
docs/           zadanie ďalšej úlohy (nový formát výsledkov)
vysledky/       behy: run.json, requests.jsonl, monitor.csv, server.log (jeden priečinok = jeden beh)
stare_vysledky/ výstupy v starom formáte, pilot zo septembra
```

## Postup na každom stroji

```bash
git pull
python3 skripty/compare_frameworks.py --n 10 --only ollama     # 3 opakovania, každé vlastný priečinok
git add vysledky && git commit -m "beh: <platforma> <framework>" && git push
```

Skripty používajú len štandardnú knižnicu Pythonu; voliteľne `psutil`, `pynvml` (NVIDIA), `matplotlib`.
