"""FinQA: prompt, kategórie otázok a verziované vyhodnotenie odpovedí (bez závislosti na inferencii)."""

import math
import re

SCORING_VERSION = "2.0"
NUMBER = r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
ANSWER = re.compile(rf"\$?\s*({NUMBER})\s*(%)?\.?", re.I)


def parse_answer(text, variant="cot"):
    """Z odpovede modelu vyberie výsledok. Vrati dvojicu (výsledok, stav)"""

    # * a ` su iba formatovanie .md suborov, ostranme ich
    text = (text or "").strip().replace("**", "").replace("`", "")

    # Nechame iba neprazdne riadky
    lines = []
    for line in text.splitlines():
        line = line.strip()
        if line:
            lines.append(line)
    if len(lines) == 0:
        return None, "empty"

    # Vysledok hladame na poslednom riadku v tvare "Final answer: X"
    final = re.fullmatch(r"final answer\s*:\s*(.+)", lines[-1], re.I)

    if final:
        value = final.group(1)
        status = "final_answer"
    elif variant == "cot":
        # Cislo z vysvetlenia neberieme, ale ak tam nie je ani riadok s Final answer, vratime chybu
        return None, "missing_final_answer"
    else:
        value = text
        status = "bare_answer"

    if re.fullmatch(r"(?:yes|no)\.?", value, re.I):
        return value.lower().rstrip("."), status

    match = ANSWER.fullmatch(value)
    if not match:
        return None, "invalid_answer"
    number = float(
        match.group(1).replace(",", "")
    )  # Odstranenie tisicovych oddelovacov
    if not math.isfinite(number):
        return None, "nonfinite"

    return number, status


def numeric_match(pred, gold, scaled=False):
    """Porovnava odpoved modelu so spravnou odpovedou, povolena odchylka je 1%"""
    if pred is None or gold is None:
        return False

    # Odpovede typu yes/no porovnavame ako text
    if isinstance(pred, str) or isinstance(gold, str):
        return str(pred).strip().lower() == str(gold).strip().lower()

    if not math.isfinite(pred) or not math.isfinite(gold):
        return False

    # Normalizovane skore uzna aj zamenu percent a desatineho cisla
    candidates = [gold]
    if scaled:
        candidates.append(gold / 100)
        candidates.append(gold * 100)

    for value in candidates:
        if value == 0:
            tollerance = 1e-6  # 1% z nuly je 0, preto mala pevna odchylka
        else:
            tollerance = abs(value) * 0.01
        if abs(pred - value) <= tollerance:
            return True
    return False


def evaluate(text, gold, variant="cot"):
    pred, status = parse_answer(text, variant)
    # strict = presny format podla zadania, normalised = akceptuje aj percenta/desatinne cisla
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


def format_table(table):
    """Prevedie tabulku na text, riadky oddelene novym riadkom, stlpce oddelene ' | '."""
    lines = []
    for row in table:
        cells = []
        for cell in row:
            cells.append(str(cell).strip())
        lines.append(" | ".join(cells))
    return "\n".join(lines)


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

    program = item["qa"].get("program", "")

    # Najde nazvy operacii, teda slova pred zatvorkou, napr. ["divide", "subtract"]
    ops = re.findall(r"(\w+)\s*\(", program)

    if len(ops) == 0:
        return {"category": "unknown"}
    elif ops[-1].startswith("table_"):
        category = "table_agg"
    else:
        category = OP_CATEGORY.get(ops[-1], "other")

    # Kluce maju tvar "table_1" alebo "text_2", chceme iba "table" alebo "text"
    gold_inds = item["qa"].get("gold_inds")
    if gold_inds is None:
        gold_inds = {}

    kinds = []
    for key in gold_inds.keys():
        kind = key.split("_")[0]
        if kind not in kinds:
            kinds.append(kind)
    kinds.sort()

    evidence = None
    if len(kinds) > 0:
        evidence = "+".join(kinds)

    return {
        "category": category,
        "steps": len(ops),
        "evidence": evidence,
    }
