# 2026-12-07 — Real model run for the agent runtime

## Why

The agent-run tests use a fake model, so they prove the state machine but not the LLM wire path. The
first live run needed a real OpenAI-compatible model.

## What was run

Local LM Studio at `http://127.0.0.1:1234/v1`, model
`huihui-qwopus3.5-9b-v3-abliterated`, through the real `llm.complete` client and
`agent_runtime.execute_run` against the test Postgres database:

```
status  done
result  LIVE MODEL OK
rounds  1
```

The run was created with the same `create_run` API path, claimed its Postgres lease, called the real
model, saved the checkpoint and finished. No fake `llm.complete` was installed for this check.

## Limit

The production container's vendor key is not available on this Mac, so this proves the real HTTP/model
path with a real local model, not the production provider specifically. The same code path uses the
configured OpenAI-compatible endpoint in production.
