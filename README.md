# Agent runtime / execution gate

A tool-using agent should not be able to turn an unreviewed suggestion into an external write. This is a small SQLite-backed boundary between a proposal, a human decision and a tool invocation.

```sh
python3 -m unittest discover -s tests -v
python3 -m examples.demo
```

The example prepares a replacement order record. It does not send anything to a customer or modify a real shop.

The state machine is deliberately narrow:

```
pending -> approved -> running -> completed
        |                       -> failed
        -> rejected
```

The proposal binds a request ID, a registered tool and its exact JSON payload. SQLite serializes claims; two workers racing for the same approved job cannot both claim it. Every transition adds an event in the same transaction. A worker crash after claiming leaves the job running for reconciliation rather than silently retrying an external side effect.

## Trust boundary

This module runs in a trusted process. Reviewer identity is supplied by the caller, not authenticated here. It is not a sandbox, an authorization server or a tamper-proof audit log. Real deployments need authenticated reviewer and worker interfaces, protected database access, payload validation inside each registered tool, and downstream idempotency support. A committed claim is not a guarantee of exactly-once execution across an external service.

No LLM provider or shell execution is built in. Python 3.11+, standard library only.
