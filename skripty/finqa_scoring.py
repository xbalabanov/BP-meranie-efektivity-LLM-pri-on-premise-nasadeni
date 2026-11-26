"""Versioned, offline-safe FinQA answer scoring; no inference dependencies."""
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
    return any(abs(pred - value) <= (abs(value) * .01 if value else 1e-6)
               for value in candidates)


def evaluate(text, gold, variant="cot"):
    pred, status = parse_answer(text, variant)
    strict = numeric_match(pred, gold)
    normalised = numeric_match(pred, gold, scaled=True)
    valid_format = pred is not None and (variant == "cot" or status == "bare_answer")
    return {"parsed_answer": pred, "parse_status": status, "format_ok": valid_format,
            "correct_strict": strict, "correct_normalised": normalised,
            "scale_only": normalised and not strict, "scoring_version": SCORING_VERSION}
