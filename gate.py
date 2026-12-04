"""Approval and execution ledger for a small, single-host tool runner."""
import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager

def encode(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)

class Gate:
    def __init__(self,path,tools):
        self.path=path
        self.tools=dict(tools)
        with self.tx() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, tool TEXT NOT NULL, payload TEXT NOT NULL,
                state TEXT NOT NULL, result TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY, job TEXT NOT NULL,
                state TEXT NOT NULL, actor TEXT NOT NULL, ts REAL NOT NULL)""")

    @contextmanager
    def tx(self):
        db=sqlite3.connect(self.path,timeout=10)
        try:
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def event(self,db,job,state,actor):
        db.execute('INSERT INTO events(job,state,actor,ts) VALUES(?,?,?,?)',(job,state,actor,time.time()))

    def propose(self,tool,payload,request_id,actor='agent'):
        if tool not in self.tools:
            raise ValueError('unknown tool')
        if not isinstance(payload,dict) or not isinstance(request_id,str) or not request_id:
            raise ValueError('expected object payload and nonempty request ID')
        body=encode(payload)
        job=hashlib.sha256(encode([request_id,tool,payload]).encode()).hexdigest()
        with self.tx() as db:
            if db.execute('INSERT OR IGNORE INTO jobs VALUES(?,?,?,?,NULL)',(job,tool,body,'pending')).rowcount:
                self.event(db,job,'pending',actor)
        return job

    def transition(self,job,before,after,actor):
        if not actor:
            raise ValueError('actor required')
        with self.tx() as db:
            changed=db.execute('UPDATE jobs SET state=? WHERE id=? AND state=?',(after,job,before)).rowcount
            if changed!=1:
                raise RuntimeError(f'job is not {before}')
            self.event(db,job,after,actor)

    def decide(self,job,approve,reviewer):
        if type(approve) is not bool:
            raise TypeError('approve must be boolean')
        self.transition(job,'pending','approved' if approve else 'rejected',reviewer)

    def execute(self,job,worker='runner'):
        # The committed claim precedes the side effect. A crashed worker leaves
        # a running job for human reconciliation, never an automatic retry.
        with self.tx() as db:
            row=db.execute('SELECT tool,payload,state FROM jobs WHERE id=?',(job,)).fetchone()
            if not row or row[2]!='approved':
                raise RuntimeError('job is not approved')
            tool,body,_=row
            if tool not in self.tools:
                raise ValueError('tool no longer registered')
            db.execute("UPDATE jobs SET state='running' WHERE id=?",(job,))
            self.event(db,job,'running',worker)
        try:
            result=encode(self.tools[tool](json.loads(body),job))
            state='completed'
        except Exception as exc:
            # Do not log exception text, which may contain secrets.
            result=encode({'error_type':type(exc).__name__})
            state='failed'
        with self.tx() as db:
            db.execute('UPDATE jobs SET state=?,result=? WHERE id=?',(state,result,job))
            self.event(db,job,state,worker)
        return {'state':state,'result':json.loads(result)}

    def inspect(self,job):
        with self.tx() as db:
            row=db.execute('SELECT state,result FROM jobs WHERE id=?',(job,)).fetchone()
            if not row:
                raise KeyError(job)
            events=db.execute('SELECT state,actor FROM events WHERE job=? ORDER BY seq',(job,)).fetchall()
        return {'state':row[0],'result':json.loads(row[1]) if row[1] else None,
                'events':[{'state':s,'actor':a} for s,a in events]}
