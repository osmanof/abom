"""Transactional local checkpoints and per-attempt request audit, without auth headers."""
from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import sqlite3
from pathlib import Path

if os.name == 'nt':
    import msvcrt
else:
    import fcntl


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, config TEXT NOT NULL,
                status TEXT NOT NULL, step INTEGER NOT NULL, state TEXT NOT NULL,
                memory TEXT NOT NULL, error TEXT, reason TEXT,
                updated TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS steps (
                run_id TEXT NOT NULL, step INTEGER NOT NULL, state TEXT NOT NULL,
                memory TEXT NOT NULL, proposals TEXT NOT NULL, difference REAL NOT NULL,
                elapsed REAL NOT NULL, PRIMARY KEY(run_id, step));
            CREATE TABLE IF NOT EXISTS calls (
                id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, step INTEGER NOT NULL,
                agent TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL,
                request TEXT NOT NULL, response TEXT, status TEXT NOT NULL,
                input_tokens INTEGER DEFAULT 0, output_tokens INTEGER DEFAULT 0,
                elapsed REAL DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
        ''')

    @contextlib.contextmanager
    def lock(self, run_id: str):
        # Advisory process lock prevents simultaneous resume, released by OS on crash.
        directory = self.path.parent / (self.path.name + '.locks')
        directory.mkdir(exist_ok=True)
        name = hashlib.sha256(run_id.encode()).hexdigest()
        with (directory / name).open('a+b') as handle:
            try:
                if os.name == 'nt':
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                raise ValueError(f"Run is already active: {run_id}") from None
            try:
                yield
            finally:
                if os.name == 'nt':
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle, fcntl.LOCK_UN)

    def get(self, run_id):
        row = self.db.execute('SELECT * FROM runs WHERE id=?', (run_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        for key in ('config', 'state', 'memory'):
            result[key] = json.loads(result[key])
        return result

    def create(self, run_id, fingerprint, config, state):
        with self.db:
            self.db.execute('INSERT INTO runs(id,fingerprint,config,status,step,state,memory) VALUES(?,?,?,\'running\',0,?,?)',
                            (run_id, fingerprint, dumps(config), dumps(state), '{}'))
            self.db.execute('INSERT INTO steps VALUES(?,0,?,?,?,0,0)',
                            (run_id, dumps(state), '{}', '{}'))

    def status(self, run_id, status, error=None, reason=None):
        with self.db:
            self.db.execute('UPDATE runs SET status=?,error=?,reason=?,updated=CURRENT_TIMESTAMP WHERE id=?',
                            (status, error, reason, run_id))

    def checkpoint(self, run_id, step, state, memory, proposals, difference, elapsed, reason=None):
        values = (dumps(state), dumps(memory), dumps(proposals))
        with self.db:
            self.db.execute('INSERT INTO steps VALUES(?,?,?,?,?,?,?)',
                            (run_id, step, *values, difference, elapsed))
            self.db.execute('UPDATE runs SET step=?,state=?,memory=?,status=?,reason=?,error=NULL,updated=CURRENT_TIMESTAMP WHERE id=?',
                            (step, values[0], values[1], 'completed' if reason else 'running', reason, run_id))

    def begin_call(self, context, agent, provider, model, request, limit):
        with self.db:
            count = self.db.execute('SELECT count(*) FROM calls WHERE run_id=?', (context.run_id,)).fetchone()[0]
            if count >= limit:
                raise RuntimeError(f"LLM call budget exhausted ({limit})")
            cur = self.db.execute('INSERT INTO calls(run_id,step,agent,provider,model,request,status) VALUES(?,?,?,?,?,?,\'started\')',
                                  (context.run_id, context.step, agent, provider, model, dumps(request)))
            return cur.lastrowid

    def finish_call(self, call_id, status, response, elapsed, input_tokens=0, output_tokens=0):
        with self.db:
            self.db.execute('UPDATE calls SET status=?,response=?,elapsed=?,input_tokens=?,output_tokens=? WHERE id=?',
                            (status, dumps(response), elapsed, input_tokens, output_tokens, call_id))

    def export(self, run_id):
        result = self.get(run_id)
        if result is None:
            raise ValueError(f"Unknown run: {run_id}")
        result['history'] = []
        for row in self.db.execute('SELECT * FROM steps WHERE run_id=? ORDER BY step', (run_id,)):
            item = dict(row)
            for key in ('state', 'memory', 'proposals'):
                item[key] = json.loads(item[key])
            result['history'].append(item)
        result['usage'] = dict(self.db.execute('SELECT count(*) calls, coalesce(sum(input_tokens),0) input_tokens, coalesce(sum(output_tokens),0) output_tokens FROM calls WHERE run_id=?', (run_id,)).fetchone())
        return result

    def close(self):
        self.db.close()
