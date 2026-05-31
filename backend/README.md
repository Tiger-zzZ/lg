# Research API

Run the API from this directory with Python 3.11+ and uv.

```sh
uv sync --frozen --extra dev --extra a2a
uv run --no-sync uvicorn app.main:app --port 8000
```

## Choose a model

Set the following options in `backend/.env` and restart the API.

| Mode | Configuration |
| --- | --- |
| Source digest | Leave the default provider and omit `OPENAI_API_KEY`. Search with English keywords and review excerpts directly. |
| OpenAI-compatible chat | Set `OPENAI_API_KEY`. Choose `OPENAI_MODEL` and optionally set `OPENAI_BASE_URL`. |
| Claude Code | Set `RESEARCH_PROVIDER=claude-code` with a signed-in `claude` CLI on the server's PATH. The API loads only `deep_research`, including team mode. |

With a model, the planner launches up to three searches in parallel. The reviewer checks the draft against the original excerpts. It can request one follow-up search and one revision. A revised report must pass a second review before the graph asks for approval.

See [the settings example](.env.example) and [A2A worker instructions](../extras/a2a/README.md). Search queries go to the configured worker or directly to the search providers. With a model configured, the question and excerpts also go to the model provider.

## Research requests

Create a thread and use its UUID for each call.

```sh
curl -s http://127.0.0.1:8000/threads -H 'Content-Type: application/json' \
  -d '{"graph_id":"deep_research"}'

curl -N http://127.0.0.1:8000/runs/stream -H 'Content-Type: application/json' \
  -d '{"graph_id":"deep_research","thread_id":"<uuid>","message":"solar photovoltaics"}'
```

Add `"team": true` to the initial message to assign a separate analyst to each query that returns evidence. Analysts read their own excerpts in parallel. The writer receives their cited notes and the source material. A standard report takes up to five model calls. Team mode adds up to four more.

Each server-sent event contains one JSON object.

- `progress` includes the stage and search queries. At the `analyst` stage, `analyst` identifies the reader, `source_ids` lists its evidence and `status` is `started` or `completed`. Completed events include `notes`. Review events include `feedback` when the reviewer explains a decision.
- `source` has a numeric ID, title, URL and excerpt. IDs follow query order and remain stable during follow-up searches.
- `interrupt` contains `value.draft` and `value.draft_id`. Send the matching ID with `approve` or `reject`.

```sh
curl -N http://127.0.0.1:8000/runs/stream -H 'Content-Type: application/json' \
  -d '{"graph_id":"deep_research","thread_id":"<uuid>","draft_id":"<draft-uuid>","resume":"approve"}'
```

Approval emits a `report` event with a download URL. `GET /threads/{thread_id}/report` returns the latest approved Markdown file or 404. Rejection leaves any earlier approved file untouched. Either decision frees the thread for a new question. A successful stream ends with `done`. Failures emit `error`.

## Runtime

- `GET /health` shows model availability, A2A configuration and checkpoint storage. `GET /graphs` lists all graphs.
- `hello` exercises tool approval. `supervisor` coordinates research, writing and critique. Both require an OpenAI-compatible model with tool calling. Supervisor events include the worker name in `agent`.
- In-memory checkpoints expire on restart. Set `DATABASE_URL` to use PostgreSQL. Approved files live at `WORKSPACE_DIR/{thread_id}.md` in either mode.
- The API is for local use. Run one worker and keep it on loopback. Thread IDs identify reports and the server has no login.

## Verification

```sh
uv run --no-sync pytest
uv run --no-sync python -m tests.demo
```

The tests run offline. The demo serves a fixed solar-panel example at `http://127.0.0.1:8010` and removes its temporary reports on exit.
