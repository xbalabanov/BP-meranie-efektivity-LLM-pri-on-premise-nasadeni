"""BookSQL: načítanie otázok, bezpečné spúšťanie SQL a hodnotenie odpovedí.

Odpoveď modelu je SQL dotaz. Spustíme ho nad databázou a jeho výsledok porovnáme
s výsledkom referenčného (správneho) dotazu. Je to lokálna metrika na jednej
databáze, nie oficiálne skóre BookSQL.

Databáza má všetky texty malými písmenami, ale referenčné dotazy píšu mená
s veľkými ("Aaron Allen"). Preto texty v referenčnom aj vygenerovanom SQL pred
spustením zmeníme na malé písmená, ale iba ak sú v databáze naozaj všetky malé.

Otázky, ktorých správny výsledok je prázdny alebo iba NULL, nepoužívame: taký
výsledok by náhodou dalo aj veľa nesprávnych dotazov.
"""

from collections import Counter
import datetime
import json
import math
from pathlib import Path
import re
import sqlite3
import time

from meranie.pomocne import file_sha256 as sha256

SCORING_VERSION = "booksql-execution-1.1"
# Staršie výsledky vieme stále prečítať; verzia 1.0 nemenila texty na malé písmená.
KNOWN_SCORING_VERSIONS = ("booksql-execution-1.0", SCORING_VERSION)
LITERAL_NORMALISATION = "lowercase_string_literals_without_percent"
SAMPLE_FILTER = "reference_non_empty_not_all_null"
SYSTEM_PROMPT = (
    "You write SQLite queries for an accounting database. Use only the "
    "provided schema. Return exactly one read-only SELECT query (WITH is "
    "allowed), without explanations or Markdown fences. Do not change data. "
    "Use the reference date in the prompt for relative dates."
)

# Text v uvodzovkach alebo apostrofoch , napr. 'Invoice'
LITERAL = re.compile(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"")

MAX_RESULT_BYTES = 16 * 1024 * 1024  # najväčší povolený výsledok dotazu (16 MiB)

# Co smie SQL dotaz robit. Iba citat tabulky a volat funkcie, ktore sa spravaju deterministicky a nepracuju so subormi.
ALLOWED_ACTIONS = (
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    sqlite3.SQLITE_RECURSIVE,
)
# Funkcie, ktore sa nesmu volat, pretoze mozu citat alebo zapisovat subory, alebo generovat nahodne cisla.
FORBIDDEN_FUNCTIONS = (
    "load_extension",
    "writefile",
    "readfile",
    "random",
    "randomblob",
)
DATE_FUNCTIONS = ("date", "time", "datetime", "julianday", "unixepoch", "strftime")

# ======================================================================
# Načítanie otázok
# ======================================================================


def load_data(path):
    """Nacita otazky a skontroluje ich. Nazvy poli zjednoti na question a query"""

    rows = json.loads(Path(path).read_text())
    if not isinstance(rows, list) or not rows:
        raise ValueError("BookSQL: očakáva sa neprázdny JSON zoznam otázok.")

    result = []
    ids = set()
    databases = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"BookSQL: neplatná položka {index}.")

        # Rozne verzie datasetu pouzivaju rozne nazvy poli, zjednotime ich na question a query.
        question = row.get("question", row.get("Query"))
        query = row.get("query", row.get("SQL"))
        difficulty = row.get("difficulty", row.get("Levels", row.get("Level")))

        if not isinstance(question, str) or not question.strip():
            raise ValueError(f"BookSQL: chýba question v položke {index}.")
        if not isinstance(query, str) or not query.strip():
            raise ValueError(
                f"BookSQL: chýba referenčné query v položke {index}; "
                "použi val.json, nie test.json."
            )

        # Ak otázka nemá ID, vytvoríme ho z názvu súboru a poradia.
        question_id = str(row.get("id", f"booksql:{Path(path).stem}:{index}"))
        if question_id in ids:
            raise ValueError(f"BookSQL: duplicitné ID {question_id}.")
        ids.add(question_id)

        item = dict(row)
        item["id"] = question_id
        item["question"] = question
        item["query"] = query
        item["difficulty"] = difficulty
        result.append(item)
        if row.get("db_id"):
            databases.add(row["db_id"])

    if len(databases) > 1:
        raise ValueError("BookSQL: tento adaptér podporuje jednu účtovnú databázu.")
    return result


# ======================================================================
# Spracovanie textu SQL dotazu
# ======================================================================


def parse_sql(text):
    """Z odpovede modelu vyberie SQL dotaz; None, ak to nie je SELECT ani WITH."""
    sql = (text or "").strip()

    # Model niekedy zabalí dotaz do Markdown bloku ```sql ... ```
    fence = re.fullmatch(r"```(?:sql|sqlite)?\s*\n(.*?)\n```", sql, re.I | re.S)
    if fence:
        sql = fence.group(1).strip()

    # Chyby v zápise a zakázané príkazy odhalí samotné SQLite pri spustení.
    if not re.match(r"^(?:SELECT|WITH)\b", sql, re.I):
        return None
    return sql


def lowercase_literal(match):
    """Jeden najdeny text zmeni na male pismena, text s % necha (napr. '%Y')"""
    text = match.group(0)

    if "%" in text:
        return text

    return text.lower()


def normalise_literals(sql):
    """Zmeni texty v SQL na male pismena, klucove slova a nazvy stlpcov nemeni"""

    return LITERAL.sub(lowercase_literal, sql)


def requires_order(sql):
    """Zisti ci SQL obsahuje ORDER BY mimo komentarov a textov. Ak ano, poradie riadkov je dolezite."""

    # Najprv odstránime komentáre a texty, lebo aj v nich môže byť "ORDER BY".
    stripped = re.sub(
        r"--[^\n]*|/\*.*?\*/|'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|`[^`]*`|\[[^]]*\]",
        " ",
        sql,
        flags=re.S,
    )

    return re.search(r"\bORDER\s+BY\b", stripped, re.I) is not None


# ======================================================================
# Databáza: iba na čítanie, s pevným dátumom a limitmi
# ======================================================================


def authorize(action, arg1, arg2, db, source):
    """SQLite sa touto funkciou pýta, či je daná operácia v dotaze povolená."""

    if action not in ALLOWED_ACTIONS:
        return sqlite3.SQLITE_DENY

    # Pri volaní funkcie je v arg2 jej názov.
    if action == sqlite3.SQLITE_FUNCTION and str(arg2).lower() in FORBIDDEN_FUNCTIONS:
        return sqlite3.SQLITE_DENY

    return sqlite3.SQLITE_OK


def constant_function(value):
    """Vytvorí funkciu, ktorá vždy vráti tú istú hodnotu."""

    def constant():
        return value

    return constant


def frozen_date_function(name, now, clock):
    """Vytvori nahradu datumovej funkcie SQLite, v ktoej je now pevne nastaveny na referencny datum"""

    def frozen(*args):
        args = list(args)
        for arg in args:
            if isinstance(arg, str) and arg.lower() in ("localtime", "utc"):
                raise ValueError(
                    "Timezone modifiers are not supported in the frozen UTC clock."
                )

        # Datum je prvy argument, iba strftime ma pred nim este format
        position = 0
        if name == "strftime":
            position = 1

        if len(args) == position:
            args.append(now)  # dátum chýba, SQLite by použilo aktuálny čas
        elif len(args) > position:
            date = args[position]
            if isinstance(date, str) and date.lower() == "now":
                args[position] = now

        # Samotný výpočet necháme na pôvodnú funkciu v druhom spojení.
        marks = ",".join(["?"] * len(args))
        return clock.execute(f"SELECT {name}({marks})", args).fetchone()[0]

    return frozen


def row_size(row):
    """Približná veľkosť riadku v bajtoch; číslo alebo NULL počítame ako 8"""
    size = 0

    for value in row:
        if isinstance(value, (bytes, str)):
            size += len(value)
        else:
            size += 8

    return size


class Database:
    """Účtovná databáza, nad ktorou sa dajú spúšťať iba dotazy na čítanie."""

    def __init__(self, path, now, timeout=5.0, max_rows=10000):
        self.path = Path(path).expanduser().resolve(strict=True)

        # Súbor -wal znamená, že do databázy ešte niekto zapisuje.
        if Path(str(self.path) + "-wal").exists():
            raise ValueError("Použi uzavretý SQLite snapshot bez WAL súboru.")

        self.now = datetime.date.fromisoformat(now).isoformat()
        if not math.isfinite(timeout) or timeout <= 0 or max_rows < 1:
            raise ValueError("SQL timeout a max_rows musia byť kladné.")

        self.timeout = timeout
        self.max_rows = max_rows

    def connect(self):
        """Otvorí databázu s ochranami. Vráti (spojenie, pomocné spojenie pre dátumy)."""

        # mode=ro: databáza sa otvorí iba na čítanie
        con = sqlite3.connect(
            self.path.as_uri() + "?mode=ro", uri=True, timeout=self.timeout
        )
        con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1024 * 1024)
        con.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 100000)
        con.execute("PRAGMA query_only=ON")
        con.enable_load_extension(False)

        clock = sqlite3.connect(":memory:")
        self._freeze_time(con, clock)
        con.set_authorizer(authorize)

        deadline = time.monotonic() + self.timeout

        def timed_out():
            # SQLite volá túto funkciu počas dotazu; hodnota 1 dotaz preruší.
            if time.monotonic() >= deadline:
                return 1
            return 0

        con.set_progress_handler(timed_out, 1000)

        return con, clock

    def _freeze_time(self, con, clock):
        """Nastaví pevný dátum, aby dotazy s "dnes" dali vždy rovnaký výsledok."""

        midnight = self.now + " 00:00:00"
        constants = {
            "current_date": self.now,
            "current_time": "00:00:00",
            "current_timestamp": midnight,
        }

        for name in constants:
            function = constant_function(constants[name])
            con.create_function(name, 0, function, deterministic=True)
        for name in DATE_FUNCTIONS:
            function = frozen_date_function(name, midnight, clock)
            con.create_function(name, -1, function, deterministic=True)

    def execute(self, sql):
        """Spustí jeden dotaz a vráti všetky riadky. Po prekročení limitu vyhodí chybu."""

        if parse_sql(sql) is None:
            raise ValueError("Očakáva sa jeden SELECT/WITH dotaz.")

        started = time.monotonic()
        con, clock = self.connect()
        try:
            rows = []
            size = 0
            for row in con.execute(sql):
                rows.append(row)
                size += row_size(row)

                # Výsledok neskracujeme, lebo skrátený by sa nedal správne porovnať.
                if len(rows) > self.max_rows or size > MAX_RESULT_BYTES:
                    raise ValueError(
                        f"Výsledok prekročil limit {self.max_rows} riadkov "
                        "alebo 16 MiB; neskracuje sa."
                    )
                if time.monotonic() - started > self.timeout:
                    raise ValueError("SQL prekročil časový limit.")

            for row in rows:
                for value in row:
                    if isinstance(value, float) and not math.isfinite(value):
                        raise ValueError("Výsledok obsahuje nekonečné číslo.")

            return rows
        finally:
            con.close()
            clock.close()

    def schema(self):
        """Vráti príkazy CREATE TABLE všetkých tabuliek; model ich dostane v prompte."""

        con = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)

        try:
            rows = con.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        finally:
            con.close()
        if not rows:
            raise ValueError("Databáza nemá používateľské tabuľky.")

        tables = []
        for row in rows:
            if row[0]:
                tables.append(row[0] + ";")

        return "\n\n".join(tables)


def quote_name(name):
    """Dá názov tabuľky alebo stĺpca do úvodzoviek, aby sa dal použiť v SQL."""

    return '"' + name.replace('"', '""') + '"'


def text_is_lowercase(path):
    """Overí, či sú všetky texty v databáze napísané malými písmenami."""

    con = sqlite3.connect(Path(path).as_uri() + "?mode=ro", uri=True)

    try:
        tables = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%'"
        ).fetchall()

        for table_row in tables:
            table = quote_name(table_row[0])
            columns = con.execute(f"PRAGMA table_info({table})").fetchall()

            for column_row in columns:
                column = quote_name(column_row[1])  # na pozícii 1 je názov stĺpca
                # Stačí nájsť jeden text s veľkým písmenom.
                found = con.execute(
                    f"SELECT 1 FROM {table} WHERE typeof({column})='text' "
                    f"AND {column} != lower({column}) LIMIT 1"
                ).fetchone()

                if found:
                    return False
        return True

    finally:
        con.close()


# ======================================================================
# Porovnanie výsledkov a výber otázok
# ======================================================================


def all_null(rows):
    """Zistí, či sú vo výsledku iba hodnoty NULL."""

    for row in rows:
        for value in row:
            if value is not None:
                return False

    return True


def reference_status(rows):
    """Posúdi správny výsledok: 'empty', 'all_null' alebo 'ok' (dá sa použiť)."""

    if not rows:
        return "empty"

    if all_null(rows):
        return "all_null"

    return "ok"


def result_match(pred, gold, ordered=False):
    """Porovná výsledok modelu so správnym. Záleží na poradí stĺpcov aj na duplicitách."""

    if ordered:
        return pred == gold

    # Counter spočíta, koľkokrát je tam ktorý riadok, takže na poradí nezáleží.
    return Counter(pred) == Counter(gold)


def select_informative(database, items, n, now, timeout=5.0, max_rows=10000):
    """Vyberie prvých n otázok, ktorých správny výsledok nie je prázdny ani iba NULL. Vráti (vybrané otázky, počty preskočených podľa dôvodu)."""

    db = Database(database, now, timeout, max_rows)
    normalise = text_is_lowercase(db.path)
    selected = []
    skipped = {}

    for item in items:
        if len(selected) == n:
            break

        sql = item["query"]

        if normalise:
            sql = normalise_literals(sql)
        try:
            status = reference_status(db.execute(sql))
        except (ValueError, sqlite3.Error):
            status = "error"

        if status == "ok":
            selected.append(item)
        else:
            skipped[status] = skipped.get(status, 0) + 1

    if len(selected) < n:
        raise ValueError(
            f"BookSQL: iba {len(selected)} otázok má neprázdnu referenciu, "
            f"požadovaných {n}."
        )

    return selected, skipped


# ======================================================================
# Hodnotenie odpovedí
# ======================================================================


def pending_score(text):
    """Predbežné hodnotenie počas merania; SQL sa spustí až po uvoľnení modelu."""

    sql = parse_sql(text)
    fenced = (text or "").strip().startswith("```")

    return {
        "parsed_answer": sql,
        "parse_status": "pending_execution",
        "format_ok": sql is not None and not fenced,
        "correct_strict": None,
        "correct_normalised": None,
        "scale_only": False,
        "scoring_version": SCORING_VERSION,
    }


class Task:
    """Vybrané otázky, databáza a správne výsledky pripravené pred meraním."""

    def __init__(self, database, data, now, timeout=5.0, max_rows=10000):
        self.db = Database(database, now, timeout, max_rows)
        self.schema = self.db.schema()
        self.normalise = text_is_lowercase(self.db.path)

        literal_normalisation = None
        if self.normalise:
            literal_normalisation = LITERAL_NORMALISATION

        # Údaje o databáze a hodnotení, idú do run.json.
        self.metadata = {
            "file": str(self.db.path),
            "sha256": sha256(self.db.path),
            "schema": self.schema,
            "reference_date": self.db.now,
            "timeout_s": timeout,
            "max_rows": max_rows,
            "sqlite_version": sqlite3.sqlite_version,
            "metric": "local_execution",
            "comparison": "exact_values_bag_or_ordered",
            "evaluation_scope": "after_model_unload",
            "text_values_lowercase": self.normalise,
            "literal_normalisation": literal_normalisation,
            "sample_filter": SAMPLE_FILTER,
        }

        self.gold = {}  # ID otázky -> správny výsledok
        for item in data:
            self.gold[item["id"]] = self._reference_rows(item)

    def _reference_rows(self, item):
        """Spustí referenčný dotaz a overí, že jeho výsledok sa dá použiť."""

        try:
            rows = self.db.execute(self.executable(item["query"]))
        except (ValueError, sqlite3.Error) as error:
            raise ValueError(f"Referenčný SQL {item['id']} zlyhal: {error}") from error

        status = reference_status(rows)

        if status != "ok":
            kind = "iba NULL"

            if status == "empty":
                kind = "prázdny"

            raise ValueError(
                f"Referenčný SQL {item['id']} má {kind} výsledok; taká otázka "
                "nerozlišuje správny a nesprávny dotaz, vyber inú vzorku."
            )

        return rows

    def executable(self, sql):
        """Upraví dotaz do podoby, v akej sa spustí."""

        if self.normalise:
            return normalise_literals(sql)

        return sql

    def prompt(self, item):
        """Text otázky pre model: tabuľky, pevný dátum a samotná otázka."""

        return (
            f"SQLite schema:\n{self.schema}\n\n"
            f"Reference date (UTC): {self.db.now}\n"
            f"Question: {item['question']}\nSQL:"
        )

    def score(self, row):
        """Spustí SQL z jednej odpovede a porovná výsledok so správnym."""

        score = pending_score(row.get("raw_response"))

        # Odpoved je nespravna, kym sa nepreveri spustenim SQL a porovnanim vysledkov
        score["correct_strict"] = False
        score["correct_normalised"] = False
        score["parse_status"] = "invalid_sql"
        score["execution_error"] = None

        if row.get("error"):
            score["parse_status"] = "request_error"
            score["format_ok"] = False
            score["parsed_answer"] = None

            return score
        if not score["parsed_answer"]:
            return score

        try:
            executed = self.executable(score["parsed_answer"])

            if executed != score["parsed_answer"]:
                score["executed_sql"] = executed
            # Spustí sa SQL a výsledok sa porovná so správnym.
            pred = self.db.execute(executed)
            gold = self.gold[row["question_id"]]

            # Na poradí riadkov záleží, iba ak ho určuje referenčný dotaz.
            ordered = requires_order(row["gold_answer"])
            correct = result_match(pred, gold, ordered)
        except (ValueError, sqlite3.Error) as error:
            score["parse_status"] = "execution_error"
            score["execution_error"] = str(error)
            return score

        score["correct_strict"] = correct
        score["correct_normalised"] = correct
        score["parse_status"] = "executed"
        score["predicted_row_count"] = len(pred)
        score["gold_row_count"] = len(gold)
        status = reference_status(gold)
        score["gold_empty"] = status == "empty"
        score["gold_all_null"] = status == "all_null"
        score["ordered"] = ordered

        return score


def score_run(task, path):
    """Ohodnotí všetky odpovede behu a uloží ich do evaluation.json."""

    path = Path(path)
    if sha256(task.db.path) != task.metadata["sha256"]:
        raise ValueError("Databáza sa od prípravy referencií zmenila.")

    requests_path = path / "requests.jsonl"
    scores = []
    for line in requests_path.read_text().splitlines():
        row = json.loads(line)
        score = {"question_id": row["question_id"]}
        score.update(task.score(row))
        scores.append(score)

    # Hash prepojí hodnotenie s presnými odpoveďami, z ktorých vzniklo.
    document = {
        "scoring_version": SCORING_VERSION,
        "requests_sha256": sha256(requests_path),
        "scores": scores,
    }

    # "x" = vytvor nový súbor; existujúce hodnotenie sa nikdy neprepíše.
    with (path / "evaluation.json").open("x") as stream:
        json.dump(document, stream, ensure_ascii=False, indent=2)

    return scores
