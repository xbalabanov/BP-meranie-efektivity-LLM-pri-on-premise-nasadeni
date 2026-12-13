#!/usr/bin/env python3
"""
Test: model v Ollame odpovedá na otázky z FinQA.
Meria čas a tokeny (z odpovede Ollamy) a porovnáva odpoveď so správnou.

Použitie:
    python3 archiv/finqa_test.py --model gemma4:e4b --n 10
    python3 archiv/finqa_test.py --model gemma4:e4b --n 10 --prompt cot
    python3 archiv/finqa_test.py --model gemma4:e4b --n 10 --think on
    python3 archiv/finqa_test.py --model gemma4:e4b --n 10 --shots 3            # few-shot
    python3 archiv/finqa_test.py --model gemma4:e4b --n 10 --shots 3 --prompt cot

Few-shot príklady sa vyberajú z TRÉNINGOVEJ sady (data/finqa/train.json),
nikdy z testovacej. Výber je deterministický, takže každý beh má rovnaké príklady.
Iba štandardná knižnica Pythonu, nič netreba inštalovať.
"""
import argparse, csv, json, os, re, time, urllib.request, urllib.error

# Koreň repozitára – cesty fungujú bez ohľadu na to, odkiaľ sa skript spustí.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

OLLAMA_URL = "http://localhost:11434/api/chat"

PROMPTS = {
    # iba odpoveď, bez priestoru na výpočet
    "answer": (
        "You are a financial analyst. Answer the question using the report excerpt "
        "and the table. Reply with ONLY the final answer: a single number "
        "(no units, no % sign, no explanation), or 'yes'/'no' if asked."
    ),
    # krátky výpočet krok za krokom, odpoveď na konci
    "cot": (
        "You are a financial analyst. Answer the question using the report excerpt "
        "and the table. Briefly show the calculation step by step. On the last line "
        "write exactly 'Final answer: X' where X is a single number (no units, "
        "no % sign) or 'yes'/'no'."
    ),
}


# ---------------------------------------------------------------- prompt

def format_table(table):
    return "\n".join(" | ".join(str(c) for c in row) for row in table)


def build_prompt(item):
    pre = " ".join(item.get("pre_text", []))
    post = " ".join(item.get("post_text", []))
    return (
        f"Report text (before table):\n{pre}\n\n"
        f"Table:\n{format_table(item.get('table', []))}\n\n"
        f"Report text (after table):\n{post}\n\n"
        f"Question: {item['qa']['question']}\nAnswer:"
    )


# ---------------------------------------------------------------- few-shot

OPS = {
    "add": lambda a, b: a + b,
    "subtract": lambda a, b: a - b,
    "multiply": lambda a, b: a * b,
    "divide": lambda a, b: a / b,
    "exp": lambda a, b: a ** b,
    "greater": lambda a, b: "yes" if a > b else "no",
}
OP_SYMBOL = {"add": "+", "subtract": "-", "multiply": "*", "divide": "/", "exp": "^"}


def parse_arg(arg, results):
    arg = arg.strip()
    if arg.startswith("#"):
        return results[int(arg[1:])]
    if arg.startswith("const_"):
        v = arg[len("const_"):]
        return -float(v[1:]) if v.startswith("m") else float(v)
    return float(arg.replace(",", "").replace("%", ""))


def execute_program(program):
    """Vykoná FinQA program, napr. 'subtract(5829, 5735), divide(#0, 5735)'.
    Vráti (výsledok, zoznam krokov) alebo None, ak program nevie spracovať."""
    steps_raw = re.findall(r"(\w+)\(([^()]*)\)", program)
    if not steps_raw:
        return None
    results, steps = [], []
    try:
        for op, args in steps_raw:
            if op not in OPS:          # napr. table_sum -> preskočiť
                return None
            a_s, b_s = [x.strip() for x in args.split(",")]
            a, b = parse_arg(a_s, results), parse_arg(b_s, results)
            res = OPS[op](a, b)
            results.append(res)
            steps.append((op, a, b, res))
    except (ValueError, IndexError, ZeroDivisionError):
        return None
    return results[-1], steps


def fmt(x):
    return x if isinstance(x, str) else f"{x:.5g}"


def example_answer(item, steps, prompt_mode):
    gold = item["qa"]["exe_ans"]
    if prompt_mode == "answer":
        return fmt(gold)
    lines = []
    for i, (op, a, b, res) in enumerate(steps, 1):
        if op == "greater":
            lines.append(f"Step {i}: is {fmt(a)} greater than {fmt(b)}? {res}")
        else:
            lines.append(f"Step {i}: {fmt(a)} {OP_SYMBOL[op]} {fmt(b)} = {fmt(res)}")
    lines.append(f"Final answer: {fmt(gold)}")
    return "\n".join(lines)


def select_shots(train, k):
    """Deterministicky vyberie k krátkych, overených príkladov rôznych typov:
    percentuálna zmena, yes/no, jednoduchý rozdiel, podiel, ďalšie."""
    candidates = []
    for item in train:
        qa = item.get("qa", {})
        prog, gold = qa.get("program", ""), qa.get("exe_ans")
        if not prog or gold is None:
            continue
        ex = execute_program(prog)
        if ex is None:
            continue
        res, steps = ex
        # overiť, že program dá anotovanú odpoveď
        if isinstance(gold, str) or isinstance(res, str):
            if str(res) != str(gold).strip().lower():
                continue
        elif abs(res - gold) > max(1e-3 * abs(gold), 1e-6):
            continue
        ops = [s[0] for s in steps]
        if "greater" in ops:
            cat = "yes_no"
        elif ops == ["subtract", "divide"]:
            cat = "pct_change"
        elif ops == ["subtract"]:
            cat = "difference"
        elif ops == ["divide"]:
            cat = "ratio"
        else:
            cat = "other"
        length = len(build_prompt(item))
        candidates.append((cat, length, item, steps))

    order = ["pct_change", "yes_no", "difference", "ratio", "other"]
    chosen = []
    for cat in order:
        pool = sorted([c for c in candidates if c[0] == cat], key=lambda c: c[1])
        if pool:
            chosen.append(pool[0])
        if len(chosen) == k:
            break
    # ak treba viac príkladov, doplniť ďalšie najkratšie
    if len(chosen) < k:
        used = {id(c[2]) for c in chosen}
        rest = sorted([c for c in candidates if id(c[2]) not in used], key=lambda c: c[1])
        chosen += rest[: k - len(chosen)]
    return chosen


def build_shot_messages(shots, prompt_mode):
    msgs = []
    for cat, _, item, steps in shots:
        msgs.append({"role": "user", "content": build_prompt(item)})
        msgs.append({"role": "assistant", "content": example_answer(item, steps, prompt_mode)})
    return msgs


# ---------------------------------------------------------------- Ollama

def call_ollama(model, messages, num_ctx, think, num_predict):
    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {"temperature": 0, "num_ctx": num_ctx, "num_predict": num_predict},
    }
    if think is not None:
        payload["think"] = think
    req = urllib.request.Request(
        OLLAMA_URL, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        # model nepodporuje parameter "think" -> skús bez neho
        if think is not None and e.code == 400:
            return call_ollama(model, messages, num_ctx, None, num_predict)
        raise


# ---------------------------------------------------------------- vyhodnotenie

def parse_number(text):
    t = text.strip().lower()
    # ak je v odpovedi "final answer:", ber iba to, čo nasleduje za posledným výskytom
    idx = t.rfind("final answer")
    if idx != -1:
        t = t[idx + len("final answer"):].lstrip(" :*")
    t = t.replace("$", "").replace("*", "").strip()
    if re.match(r"yes\b", t):
        return "yes"
    if re.match(r"no\b", t):
        return "no"
    nums = re.findall(r"-?\d[\d,]*\.?\d*|-?\.\d+", t)
    if not nums:
        return None
    try:
        return float(nums[0].replace(",", ""))
    except ValueError:
        return None


def is_correct(pred, gold):
    if pred is None:
        return False
    if isinstance(gold, str) or isinstance(pred, str):
        return str(pred) == str(gold).strip().lower()
    # FinQA niekedy uvádza percentá ako desatinné číslo (0.12 vs 12 %)
    # čisto relatívna tolerancia 1 % (absolútna len pri nule)
    for cand in (gold, gold * 100, gold / 100):
        tol = 0.01 * abs(cand) if cand != 0 else 1e-6
        if abs(pred - cand) <= tol:
            return True
    return False


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gemma4:e4b")
    ap.add_argument("--data", default=os.path.join(ROOT, "data", "finqa", "test.json"))
    ap.add_argument("--train", default=os.path.join(ROOT, "data", "finqa", "train.json"),
                    help="odtiaľto sa berú few-shot príklady")
    ap.add_argument("--n", type=int, default=10, help="počet otázok")
    ap.add_argument("--shots", type=int, default=0, help="počet few-shot príkladov (0 = zero-shot)")
    ap.add_argument("--num_ctx", type=int, default=8192)
    ap.add_argument("--think", choices=["off", "on"], default="off")
    ap.add_argument("--prompt", choices=["answer", "cot"], default="answer",
                    help="answer = iba číslo, cot = výpočet krok za krokom")
    ap.add_argument("--num_predict", type=int, default=None,
                    help="max. výstupných tokenov (predvolene 64 / 1024 pri cot alebo think)")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    data = json.load(open(args.data))[: args.n]
    think = args.think == "on"
    system = PROMPTS[args.prompt]
    num_predict = args.num_predict or (1024 if (think or args.prompt == "cot") else 64)

    shot_msgs = []
    if args.shots > 0:
        train = json.load(open(args.train))
        test_ids = {d.get("id") for d in json.load(open(args.data))}
        train = [t for t in train if t.get("id") not in test_ids]  # poistka proti úniku
        shots = select_shots(train, args.shots)
        shot_msgs = build_shot_messages(shots, args.prompt)
        print(f"Few-shot príklady ({len(shots)}): " +
              ", ".join(f"{c[2].get('id')} [{c[0]}]" for c in shots))

    base_messages = [{"role": "system", "content": system}] + shot_msgs
    prefix_chars = sum(len(m["content"]) for m in base_messages)

    tag = (f"{args.model.replace(':', '_').replace('/', '_')}_{args.prompt}"
           f"_think-{args.think}_shots-{args.shots}")
    out = args.out or os.path.join(ROOT, "archiv", "stare_vysledky", f"vysledky_{tag}.csv")

    print(f"Model: {args.model} | otázok: {len(data)} | num_ctx: {args.num_ctx} | "
          f"prompt: {args.prompt} | think: {args.think} | shots: {args.shots} | "
          f"num_predict: {num_predict}")
    print("Zahrievací beh (nezapočítava sa)...")
    call_ollama(args.model, [{"role": "user", "content": "Say OK."}],
                args.num_ctx, think, 8)

    fields = ["id", "question", "gold", "raw_answer", "thinking_chars", "pred", "correct",
              "prompt_tokens", "output_tokens", "load_s", "prompt_eval_s",
              "prompt_tok_per_s", "gen_s", "gen_tok_per_s", "total_s", "wall_s"]
    rows = []
    for i, item in enumerate(data, 1):
        prompt = build_prompt(item)
        messages = base_messages + [{"role": "user", "content": prompt}]

        # hrubý odhad dĺžky (~3,5 znaku na token) – Ollama príliš dlhý vstup potichu oreže
        est_tokens = (prefix_chars + len(prompt)) / 3.5
        if est_tokens + num_predict > args.num_ctx:
            print(f"  ⚠ odhad ~{est_tokens:.0f} tok vstupu + {num_predict} výstupu "
                  f"> num_ctx {args.num_ctx} – zvýš --num_ctx")

        t0 = time.perf_counter()
        r = call_ollama(args.model, messages, args.num_ctx, think, num_predict)
        wall = time.perf_counter() - t0

        ns = 1e9
        p_n, p_d = r.get("prompt_eval_count", 0), r.get("prompt_eval_duration", 0)
        e_n, e_d = r.get("eval_count", 0), r.get("eval_duration", 0)
        raw = r["message"]["content"]
        gold = item["qa"].get("exe_ans")
        pred = parse_number(raw)
        ok = is_correct(pred, gold)

        row = {
            "id": item.get("id"), "question": item["qa"]["question"],
            "gold": gold, "raw_answer": raw.strip()[-300:],
            "thinking_chars": len(r["message"].get("thinking") or ""), "pred": pred,
            "correct": ok, "prompt_tokens": p_n, "output_tokens": e_n,
            "load_s": round(r.get("load_duration", 0) / ns, 3),
            "prompt_eval_s": round(p_d / ns, 3),
            "prompt_tok_per_s": round(p_n / (p_d / ns), 1) if p_d else None,
            "gen_s": round(e_d / ns, 3),
            "gen_tok_per_s": round(e_n / (e_d / ns), 1) if e_d else None,
            "total_s": round(r.get("total_duration", 0) / ns, 3),
            "wall_s": round(wall, 3),
        }
        rows.append(row)
        print(f"[{i}/{len(data)}] {'✓' if ok else '✗'} gold={gold} pred={pred} "
              f"| vstup {p_n} tok | výstup {e_n} tok | {row['total_s']} s")

    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    n = len(rows)
    correct = sum(r["correct"] for r in rows)
    unparsed = sum(r["pred"] is None for r in rows)
    sum_out = sum(r["output_tokens"] for r in rows)
    sum_in = sum(r["prompt_tokens"] for r in rows)
    sum_gen_s = sum(r["gen_s"] for r in rows)
    sum_pp_s = sum(r["prompt_eval_s"] for r in rows)
    sum_total = sum(r["total_s"] for r in rows)
    print("\n=== Súhrn ===")
    print(f"Presnosť: {correct / n:.0%} ({correct}/{n}), neparsovateľných odpovedí: {unparsed}")
    if sum_pp_s:
        print(f"Spracovanie promptu: {sum_in / sum_pp_s:.1f} tok/s (spolu {sum_in} tok)")
    if sum_gen_s:
        print(f"Generovanie: {sum_out / sum_gen_s:.1f} tok/s (spolu {sum_out} tok)")
    print(f"Priemerný čas na otázku: {sum_total / n:.2f} s "
          f"(z toho prompt {sum_pp_s / n:.2f} s, generovanie {sum_gen_s / n:.2f} s)")
    if correct:
        print(f"Čas na 1 správnu odpoveď: {sum_total / correct:.1f} s")
    print(f"Výsledky: {out}")


if __name__ == "__main__":
    main()
