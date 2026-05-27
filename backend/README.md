# Research API

Run the API from this directory with Python 3.11+ and uv.

```sh
uv sync --frozen --extra dev --extra a2a
uv run --no-sync uvicorn app.main:app --port 8000
```

With no API key, `deep_research` searches Wikipedia and Crossref and prepares a source digest. Use English keywords for best coverage. With `OPENAI_API_KEY` in `backend/.env`, a planner generates up to three queries, a writer drafts the report and a reviewer checks the claims. The writer may revise once. Citation numbers are checked against the retrieved sources before approval.

See [the settings example](.env.example) and [A2A worker instructions](../extras/a2a/README.md). Search queries go to the configured worker or directly to the search providers. With a model configured, the question and excerpts also go to the model provider.

## Research requests

Create a thread and use its UUID for each call.

```sh
curl -s http://127.0.0.1:8000/threads -H 'Content-Type: application/json' \
  -d '{"graph_id":"deep_research"}'

curl -N http://127.0.0.1:8000/runs/stream -H 'Content-Type: application/json' \
  -d '{"graph_id":"deep_research","thread_id":"<uuid>","message":"solar photovoltaics"}'
```

Each server-sent event contains one JSON object. `progress` includes the stage and search queries. Each `source` has a numeric ID, title, URL and excerpt. The `interrupt` event contains `value.draft` and `value.draft_id`. Send the matching ID with `approve` or `reject`.

```sh
curl -N http://127.0.0.1:8000/runs/stream -H 'Content-Type: application/json' \
  -d '{"graph_id":"deep_research","thread_id":"<uuid>","draft_id":"<draft-uuid>","resume":"approve"}'
```

Approval emits a `report` event with a download URL. `GET /threads/{thread_id}/report` returns the latest approved Markdown file or 404. Rejection leaves any earlier approved file untouched. Either decision frees the thread for a new question. A successful stream ends with `done`. Failures emit `error`.

## Runtime

- `GET /health` shows model availability, A2A configuration and checkpoint storage. `GET /graphs` lists all graphs.
- `hello` exercises tool approval. `supervisor` coordinates research, writing and critique. Both require a chat model and use the same thread and stream endpoints.
- In-memory checkpoints expire on restart. Set `DATABASE_URL` to use PostgreSQL. Approved files live at `WORKSPACE_DIR/{thread_id}.md` in either mode.
- The API is for local use. Run one worker and keep it on loopback. Thread IDs identify reports and the server has no login.

## Verification

```sh
uv run --no-sync pytest
uv run --no-sync python -m tests.demo
```

The tests run offline. The demo serves a fixed solar-panel example at `http://127.0.0.1:8010` and removes its temporary reports on exit.
