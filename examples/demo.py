import json
from pathlib import Path
from tempfile import TemporaryDirectory
from gate import Gate

def prepare_replacement(payload,job):
    # Demonstration only: build a replacement record, no external write.
    return {'idempotency_key':job,'order':payload['order'],'replacement':'prepared'}

with TemporaryDirectory() as d:
    g=Gate(Path(d)/'jobs.sqlite',{'prepare_replacement':prepare_replacement})
    job=g.propose('prepare_replacement',{'order':'DEMO-104'},'incident-104')
    g.decide(job,True,'demo-reviewer')
    g.execute(job)
    print(json.dumps(g.inspect(job),indent=2))
