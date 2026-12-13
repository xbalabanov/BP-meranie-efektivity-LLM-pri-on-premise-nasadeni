"""BookSQL loading and bounded, read-only SQLite execution (standard library).

This is a local execution metric on one database, not the official leaderboard.
Reference rows are prepared before inference; predictions are scored after unload.

The published accounting database stores every text value in lowercase, while
many reference queries use title-case literals ("Aaron Allen"). When the database
is verified to contain no uppercase text, string literals in the reference and in
the generated SQL are lowercased in the same way before execution (literals with
% are kept: strftime formats and LIKE patterns). Only references whose result is
non-empty and not entirely NULL are informative; others are excluded from samples
because an empty reference also matches many wrong queries.
"""
from collections import Counter
import datetime
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import time

SCORING_VERSION = 'booksql-execution-1.1'
# Older sidecars stay readable; 1.0 executed literals unchanged and had no sample filter.
KNOWN_SCORING_VERSIONS = ('booksql-execution-1.0', SCORING_VERSION)
LITERAL_NORMALISATION = 'lowercase_string_literals_without_percent'
SAMPLE_FILTER = 'reference_non_empty_not_all_null'
_LITERAL = re.compile(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"")
SYSTEM_PROMPT = ('You write SQLite queries for an accounting database. Use only the '
                 'provided schema. Return exactly one read-only SELECT query (WITH is '
                 'allowed), without explanations or Markdown fences. Do not change data. '
                 'Use the reference date in the prompt for relative dates.')


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def load_data(path):
    """Normalize Hugging Face Query/SQL and Spider-style question/query records."""
    rows = json.loads(Path(path).read_text())
    if not isinstance(rows, list) or not rows:
        raise ValueError('BookSQL: očakáva sa neprázdny JSON zoznam otázok.')
    result, ids = [], set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f'BookSQL: neplatná položka {index}.')
        question = row.get('question', row.get('Query'))
        query = row.get('query', row.get('SQL'))
        if not isinstance(question, str) or not question.strip():
            raise ValueError(f'BookSQL: chýba question v položke {index}.')
        if not isinstance(query, str) or not query.strip():
            raise ValueError(f'BookSQL: chýba referenčné query v položke {index}; použi val.json, nie test.json.')
        ident = str(row.get('id', f'booksql:{Path(path).stem}:{index}'))
        if ident in ids:
            raise ValueError(f'BookSQL: duplicitné ID {ident}.')
        ids.add(ident)
        result.append({**row, 'id': ident, 'question': question, 'query': query,
                       'difficulty': row.get('difficulty', row.get('Levels', row.get('Level')))})
    databases = {r.get('db_id') for r in result if r.get('db_id')}
    if len(databases) > 1:
        raise ValueError('BookSQL: tento adaptér podporuje jednu účtovnú databázu.')
    return result


def parse_sql(text):
    value = (text or '').strip()
    fence = re.fullmatch(r'```(?:sql|sqlite)?\s*\n(.*?)\n```', value, re.I | re.S)
    if fence:
        value = fence.group(1).strip()
    # SQLite itself validates syntax, multiple statements and write permissions.
    if not re.match(r'^(?:SELECT|WITH)\b', value, re.I):
        return None
    return value


class Database:
    def __init__(self, path, now, timeout=5.0, max_rows=10000):
        self.path = Path(path).expanduser().resolve(strict=True)
        if Path(str(self.path) + '-wal').exists():
            raise ValueError('Použi uzavretý SQLite snapshot bez WAL súboru.')
        self.now = datetime.date.fromisoformat(now).isoformat()
        if not math.isfinite(timeout) or timeout <= 0 or max_rows < 1:
            raise ValueError('SQL timeout a max_rows musia byť kladné.')
        self.timeout, self.max_rows = timeout, max_rows

    def connect(self):
        con = sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True, timeout=self.timeout)
        con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1024 * 1024)
        con.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 100000)
        con.execute('PRAGMA query_only=ON')
        con.enable_load_extension(False)
        # Freeze CURRENT_* as well as date('now')/strftime(..., 'now').
        clock = sqlite3.connect(':memory:')
        for name, value in [('current_date', self.now), ('current_time', '00:00:00'),
                            ('current_timestamp', self.now + ' 00:00:00')]:
            con.create_function(name, 0, lambda value=value: value, deterministic=True)
        for name in ('date', 'time', 'datetime', 'julianday', 'unixepoch', 'strftime'):
            def frozen(*args, name=name):
                args = list(args)
                if any(isinstance(a, str) and a.lower() in ('localtime', 'utc') for a in args):
                    raise ValueError('Timezone modifiers are not supported in the frozen UTC clock.')
                pos = 1 if name == 'strftime' else 0
                if len(args) == pos:
                    args.append(self.now + ' 00:00:00')
                elif len(args) > pos and isinstance(args[pos], str) and args[pos].lower() == 'now':
                    args[pos] = self.now + ' 00:00:00'
                return clock.execute(f'SELECT {name}({",".join("?" for _ in args)})', args).fetchone()[0]
            con.create_function(name, -1, frozen, deterministic=True)
        allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
                   sqlite3.SQLITE_RECURSIVE}
        def authorize(action, arg1, arg2, db, source):
            if action not in allowed or (action == sqlite3.SQLITE_FUNCTION and
                                        str(arg2).lower() in ('load_extension', 'writefile', 'readfile',
                                                              'random', 'randomblob')):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        con.set_authorizer(authorize)
        deadline = time.monotonic() + self.timeout
        con.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        return con, clock

    def execute(self, sql):
        if parse_sql(sql) is None:
            raise ValueError('Očakáva sa jeden SELECT/WITH dotaz.')
        started = time.monotonic()
        con, clock = self.connect()
        try:
            cur = con.execute(sql)
            rows, size = [], 0
            for row in cur:
                rows.append(row)
                size += sum(len(v) if isinstance(v, (bytes, str)) else 8 for v in row)
                if len(rows) > self.max_rows or size > 16 * 1024 * 1024:
                    raise ValueError(f'Výsledok prekročil limit {self.max_rows} riadkov alebo 16 MiB; neskracuje sa.')
                if time.monotonic() - started > self.timeout:
                    raise ValueError('SQL prekročil časový limit.')
            if any(isinstance(v, float) and not math.isfinite(v) for r in rows for v in r):
                raise ValueError('Výsledok obsahuje nekonečné číslo.')
            return rows
        finally:
            con.close()
            clock.close()

    def schema(self):
        con = sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True)
        try:
            rows = con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
            if not rows:
                raise ValueError('Databáza nemá používateľské tabuľky.')
            return '\n\n'.join(r[0] + ';' for r in rows if r[0])
        finally:
            con.close()


def normalise_literals(sql):
    """Lowercase quoted literals except those with %; keywords and comments stay unchanged."""
    return _LITERAL.sub(lambda m: m.group(0) if '%' in m.group(0) else m.group(0).lower(), sql)


def text_is_lowercase(path):
    """True if no TEXT value in any user table differs from its lowercase form."""
    con = sqlite3.connect(Path(path).as_uri() + '?mode=ro', uri=True)
    try:
        for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                    "AND name NOT LIKE 'sqlite_%'").fetchall():
            quoted = '"' + table.replace('"', '""') + '"'
            for column in con.execute(f'PRAGMA table_info({quoted})').fetchall():
                col = '"' + column[1].replace('"', '""') + '"'
                if con.execute(f"SELECT 1 FROM {quoted} WHERE typeof({col})='text' "
                               f"AND {col} != lower({col}) LIMIT 1").fetchone():
                    return False
        return True
    finally:
        con.close()


def reference_status(rows):
    if not rows:
        return 'empty'
    return 'all_null' if all(v is None for r in rows for v in r) else 'ok'


def result_match(pred, gold, ordered=False):
    # Column order, duplicates, NULLs and text case matter. SQLite numeric 1 == 1.0.
    return pred == gold if ordered else Counter(pred) == Counter(gold)


def requires_order(sql):
    # Ignore keywords inside comments, string literals and quoted identifiers.
    stripped = re.sub(r"--[^\n]*|/\*.*?\*/|'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|`[^`]*`|\[[^]]*\]",
                      ' ', sql, flags=re.S)
    return bool(re.search(r'\bORDER\s+BY\b', stripped, re.I))


def pending_score(text):
    sql = parse_sql(text)
    return {'parsed_answer': sql, 'parse_status': 'pending_execution',
            'format_ok': sql is not None and not (text or '').strip().startswith('```'),
            'correct_strict': None, 'correct_normalised': None, 'scale_only': False,
            'scoring_version': SCORING_VERSION}


def select_informative(database, items, n, now, timeout=5.0, max_rows=10000):
    """First n items (in the given order) whose reference result is informative.

    Returns the items and the number skipped per reason; the order of the input
    (file order or a seeded shuffle) decides the sample, so it stays reproducible.
    """
    db = Database(database, now, timeout, max_rows)
    normalise = text_is_lowercase(db.path)
    selected, skipped = [], Counter()
    for item in items:
        if len(selected) == n:
            break
        sql = normalise_literals(item['query']) if normalise else item['query']
        try:
            status = reference_status(db.execute(sql))
        except (ValueError, sqlite3.Error):
            status = 'error'
        if status == 'ok':
            selected.append(item)
        else:
            skipped[status] += 1
    if len(selected) < n:
        raise ValueError(f'BookSQL: iba {len(selected)} otázok má neprázdnu referenciu, požadovaných {n}.')
    return selected, dict(skipped)


class Task:
    def __init__(self, database, data, now, timeout=5.0, max_rows=10000):
        self.db = Database(database, now, timeout, max_rows)
        self.schema = self.db.schema()
        self.normalise = text_is_lowercase(self.db.path)
        self.metadata = {'file': str(self.db.path), 'sha256': sha256(self.db.path),
                         'schema': self.schema, 'reference_date': self.db.now,
                         'timeout_s': timeout, 'max_rows': max_rows,
                         'sqlite_version': sqlite3.sqlite_version,
                         'metric': 'local_execution', 'comparison': 'exact_values_bag_or_ordered',
                         'evaluation_scope': 'after_model_unload',
                         'text_values_lowercase': self.normalise,
                         'literal_normalisation': LITERAL_NORMALISATION if self.normalise else None,
                         'sample_filter': SAMPLE_FILTER}
        self.gold = {}
        for item in data:
            try:
                rows = self.db.execute(self.executable(item['query']))
            except (ValueError, sqlite3.Error) as error:
                raise ValueError(f'Referenčný SQL {item["id"]} zlyhal: {error}') from error
            status = reference_status(rows)
            if status != 'ok':
                kind = 'prázdny' if status == 'empty' else 'iba NULL'
                raise ValueError(f'Referenčný SQL {item["id"]} má {kind} výsledok; taká otázka '
                                 'nerozlišuje správny a nesprávny dotaz, vyber inú vzorku.')
            self.gold[item['id']] = rows

    def executable(self, sql):
        return normalise_literals(sql) if self.normalise else sql

    def prompt(self, item):
        return (f'SQLite schema:\n{self.schema}\n\nReference date (UTC): {self.db.now}\n'
                f'Question: {item["question"]}\nSQL:')

    def score(self, row):
        score = pending_score(row.get('raw_response'))
        score.update(correct_strict=False, correct_normalised=False,
                     parse_status='invalid_sql', execution_error=None)
        if row.get('error'):
            score.update(parse_status='request_error', format_ok=False, parsed_answer=None)
            return score
        if not score['parsed_answer']:
            return score
        try:
            executed = self.executable(score['parsed_answer'])
            if executed != score['parsed_answer']:
                score['executed_sql'] = executed
            pred = self.db.execute(executed)
            # SQLite parsing establishes valid SQL; ORDER BY in reference makes row
            # order significant (conservative if a nested query also orders rows).
            ordered = requires_order(row['gold_answer'])
            gold = self.gold[row['question_id']]
            ok = result_match(pred, gold, ordered)
            score.update(correct_strict=ok, correct_normalised=ok, parse_status='executed',
                         predicted_row_count=len(pred), gold_row_count=len(gold),
                         gold_empty=len(gold) == 0,
                         gold_all_null=bool(gold) and all(v is None for r in gold for v in r),
                         ordered=ordered)
        except (ValueError, sqlite3.Error) as error:
            score.update(parse_status='execution_error', execution_error=str(error))
        return score


def score_run(task, path):
    """Add a sidecar, leaving streamed requests untouched; bind it to their hash."""
    path = Path(path)
    if sha256(task.db.path) != task.metadata['sha256']:
        raise ValueError('Databáza sa od prípravy referencií zmenila.')
    rows = [json.loads(line) for line in (path / 'requests.jsonl').read_text().splitlines()]
    scores = [{'question_id': row['question_id'], **task.score(row)} for row in rows]
    document = {'scoring_version': SCORING_VERSION,
                'requests_sha256': sha256(path / 'requests.jsonl'), 'scores': scores}
    with (path / 'evaluation.json').open('x') as stream:
        json.dump(document, stream, ensure_ascii=False, indent=2)
    return scores
