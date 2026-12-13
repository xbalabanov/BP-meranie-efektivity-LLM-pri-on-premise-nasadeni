"""FinQA: prompt, kategórie otázok a verziované vyhodnotenie odpovedí (bez závislosti na inferencii)."""

import math
import re

SCORING_VERSION = "2.0"
# Accept formatting, but never extract an arbitrary number from an explanation.
NUMBER = r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
ANSWER = re.compile(rf"\$?\s*({NUMBER})\s*(%)?\.?", re.I)


def parse_answer(text, variant="cot"):
    text = (text or "").strip().replace("**", "").replace("`", "")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return None, "empty"
    final = re.fullmatch(r"final answer\s*:\s*(.+)", lines[-1], re.I)
    if variant == "cot" and not final:
        return None, "missing_final_answer"
    value = final.group(1) if final else text
    if re.fullmatch(r"(?:yes|no)\.?", value, re.I):
        return value.lower().rstrip("."), "final_answer" if final else "bare_answer"
    match = ANSWER.fullmatch(value)
    if not match:
        return None, "invalid_answer"
    number = float(match.group(1).replace(",", ""))
    if not math.isfinite(number):
        return None, "nonfinite"
    return number, "final_answer" if final else "bare_answer"


def numeric_match(pred, gold, scaled=False):
    if pred is None or gold is None:
        return False
    if isinstance(pred, str) or isinstance(gold, str):
        return str(pred).strip().lower() == str(gold).strip().lower()
    if not math.isfinite(pred) or not math.isfinite(gold):
        return False
    candidates = (gold, gold * 100, gold / 100) if scaled else (gold,)
    return any(
        abs(pred - value) <= (abs(value) * 0.01 if value else 1e-6)
        for value in candidates
    )


def evaluate(text, gold, variant="cot"):
    pred, status = parse_answer(text, variant)
    strict = numeric_match(pred, gold)
    normalised = numeric_match(pred, gold, scaled=True)
    valid_format = pred is not None and (variant == "cot" or status == "bare_answer")
    return {
        "parsed_answer": pred,
        "parse_status": status,
        "format_ok": valid_format,
        "correct_strict": strict,
        "correct_normalised": normalised,
        "scale_only": normalised and not strict,
        "scoring_version": SCORING_VERSION,
    }


PROMPTS = {
    "answer": (
        "You are a financial analyst. Answer the question using the report excerpt "
        "and the table. Reply with ONLY the final answer: a single number "
        "(no units, no % sign, no explanation), or 'yes'/'no' if asked. "
        "Express percentages and percentage-point differences as decimal ratios "
        "(for example, 14.46% as 0.1446)."
    ),
    "cot": (
        "You are a financial analyst. Answer the question using the report excerpt "
        "and the table. Briefly show the calculation step by step. On the last line "
        "write exactly 'Final answer: X' where X is a single number (no units, "
        "no % sign) or 'yes'/'no'. Express percentages and percentage-point "
        "differences as decimal ratios (for example, 14.46% as 0.1446)."
    ),
}


# ======================================================================
# FinQA: prompt a vyhodnotenie (rovnaké ako vo finqa_test.py)
# ======================================================================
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


OP_CATEGORY = {
    "divide": "ratio",
    "subtract": "difference",
    "add": "sum",
    "multiply": "product",
    "greater": "comparison",
}


def question_category(item):
    """Kategória otázky z programu riešenia FinQA (qa.program), napr.
    'subtract(153.7, 139.9), divide(#0, 139.9)' -> ratio, 2 kroky.
    category = typ poslednej operácie, steps = počet operácií,
    evidence = odkiaľ sú čísla (table / text / table+text podľa qa.gold_inds).
    analyza.py to vie prepočítať z datasetu podľa question_id."""
    ops = re.findall(r"([a-z_]+)\(", item["qa"].get("program", ""))
    last = ops[-1] if ops else None
    if last is None:
        cat = "unknown"
    elif last.startswith("table_"):
        cat = "table_agg"
    else:
        cat = OP_CATEGORY.get(last, "other")
    kinds = sorted({k.split("_")[0] for k in (item["qa"].get("gold_inds") or {})})
    return {"category": cat, "steps": len(ops), "evidence": "+".join(kinds) or None}
