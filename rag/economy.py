"""Локальный журнал запросов, этапов и расходов. Не хранит API-ключи."""
import contextvars
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

ACTIVE = contextvars.ContextVar('rag_meter', default=None)

# Снимок опубликованных стандартных тарифов Groq, USD/1M, 20.10.2026.
# Оценка верхней границы: входные токены без скидки за provider cache.
PRICES = {'openai/gpt-oss-20b': (0.075, 0.30), 'openai/gpt-oss-120b': (0.15, 0.60)}

class Ledger:
    def __init__(self, root):
        self.path = root / 'economy.sqlite'
        root.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, created TEXT, question TEXT, '
                       'status TEXT, duration REAL, details TEXT)')

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def save(self, run):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?,?)',
                       (run.id, run.created, run.question, run.status, time.perf_counter()-run.start,
                        json.dumps(run.rows, ensure_ascii=False)))

    def history(self):
        with self.connect() as db:
            rows = db.execute('SELECT * FROM runs ORDER BY created DESC').fetchall()
        return [dict(id=r[0], created=r[1], question=r[2], status=r[3], duration=r[4], rows=json.loads(r[5])) for r in rows]

class Meter:
    def __init__(self, ledger, question):
        self.id = uuid.uuid4().hex
        self.created = datetime.now(timezone.utc).isoformat()
        self.question = question
        self.ledger = ledger
        self.start = time.perf_counter()
        self.rows = []
        self.stage = 'connection'
        self.status = 'running'

    @contextmanager
    def activate(self):
        token = ACTIVE.set(self)
        try:
            yield self
        finally:
            ACTIVE.reset(token)

    @contextmanager
    def node(self, name):
        previous, self.stage = self.stage, name
        start, before = time.perf_counter(), len(self.rows)
        ok = False
        try:
            yield
            ok = True
        finally:
            self.rows.append(dict(kind='node', stage=name, seconds=round(time.perf_counter()-start, 4),
                                  success=ok, calls=sum(x['kind']=='api' for x in self.rows[before:])))
            self.stage = previous

    def finish(self, status):
        self.status = status
        self.ledger.save(self)


def record_api(**row):
    meter = ACTIVE.get()
    if meter:
        meter.rows.append(dict(kind='api', stage=meter.stage, **row))


def summary(rows):
    calls = [r for r in rows if r['kind'] == 'api']
    return dict(calls=len(calls), input_tokens=sum(r.get('input_tokens') or 0 for r in calls),
                output_tokens=sum(r.get('output_tokens') or 0 for r in calls),
                known_plan_usd=sum(r.get('plan_usd') or 0 for r in calls),
                known_reference_usd=sum(r.get('reference_usd') or 0 for r in calls),
                unknown_usage=sum(not r.get('usage_known', False) for r in calls),
                unknown_cost=sum(r.get('plan_usd') is None for r in calls))
