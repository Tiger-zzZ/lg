# LG Research

Ask a question, inspect the evidence behind each claim and approve a Markdown report. A LangGraph workflow plans searches, gathers sources, drafts the answer and reviews it before you decide what to save.

![An offline example showing search activity, source excerpts and a draft awaiting review](docs/report.png)

## Run locally

Use Python 3.11 or later, [uv](https://docs.astral.sh/uv/) and Node.js 22.12 or later.

Start the API from the repository root.

```sh
cd backend
uv sync --frozen
uv run --frozen uvicorn app.main:app --port 8000
```

In a second terminal, start the web app.

```sh
cd frontend
npm ci
npm run dev
```

Open [127.0.0.1:3000](http://127.0.0.1:3000) and try *How do solar panels generate electricity?*

- **Source digest** works without a model key. It sends the question to English Wikipedia and Crossref, then groups the retrieved excerpts with links.
- **Deep research** uses an OpenAI-compatible chat model. Copy `backend/.env.example` to `backend/.env`, set `OPENAI_API_KEY` and restart the API. Set `OPENAI_MODEL` and `OPENAI_BASE_URL` to use another provider. The model receives the question and retrieved excerpts.

Click a citation to inspect its source. **Approve & save** writes the reviewed text to `backend/.workspace/<thread-id>.md` and enables the Markdown download. **Reject** discards the draft. Each new question gets its own thread.

## How research runs

1. The planner breaks the question into up to three searches.
2. A researcher queries Wikipedia and Crossref locally or through an A2A worker. Sources are deduplicated by URL and numbered in retrieval order.
3. The writer uses the collected excerpts to draft the report. The reviewer checks the claims and citations and can request one revision.
4. The graph checks citation numbers, appends the source links and pauses for approval. A decision applies to one draft in one thread.

The evidence consists of encyclopedia introductions and paper abstracts. Open the linked sources to check details that need the full text.

### Delegate retrieval over A2A

Run the [research worker](extras/a2a/README.md) in another terminal.

```sh
cd backend
uv run --frozen --extra a2a python ../extras/a2a/server.py
```

Set `A2A_RESEARCH_URL=http://127.0.0.1:9999/` in `backend/.env` and restart the API. When sharing the same Python environment, use `uv run --frozen --extra a2a uvicorn app.main:app --port 8000` to keep the worker dependencies installed.

The worker receives search queries over A2A 1.0 JSON-RPC and returns a structured list of sources. The coordinator handles writing, review and approval. The [backend guide](backend/README.md) covers the streaming API, persistence and additional graphs.

## Offline demo

The screenshot uses a fixed solar-panel question, two sample sources and scripted model responses. Launch these commands in separate terminals from the repository root.

```sh
cd backend
uv run --frozen --extra dev python -m tests.demo
```

```sh
cd frontend
npm ci
LG_API_PROXY=http://127.0.0.1:8010 npm run dev
```

Choose the first example. The demo uses the same workflow for every prompt and stores approved reports in a temporary directory.

## Tests

```sh
(cd backend && uv run --frozen --extra dev --extra a2a pytest)
(cd frontend && npm ci && npm run build)
```

The backend tests exercise the A2A client and worker, citation review, approval, rejection and report downloads with local fixtures.
