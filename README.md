# LG Research

Ask a question, inspect the evidence behind each claim and approve a Markdown report. A LangGraph workflow plans searches, gathers sources, drafts the answer and reviews it before you decide what to save.

![An offline example showing search activity, source excerpts and a draft awaiting review](docs/report.png)

## Run locally

Use Python 3.11+, [uv](https://docs.astral.sh/uv/) and Node.js 22.12+ with npm. On macOS or Linux, run this command from the repository root to start the web app, API and [A2A worker](extras/a2a/README.md) together.

```sh
python3 dev.py --a2a --claude-code
```

This setup uses a signed-in [Claude Code CLI](https://code.claude.com/docs/en/cli-reference) with `--safe-mode` support. Each research role runs in a temporary directory with tools, MCP servers and session persistence disabled. The launcher installs missing dependencies and checks that all three services are ready. Press Ctrl+C to stop them.

Open [LG Research](http://127.0.0.1:3000/), choose **Multi-agent** and try *How does pumped hydro store electricity, and which site conditions limit its use?* Expand **View notes** for each analyst and click a citation to compare the draft with its source.

### Other configurations

| Command | What runs |
| --- | --- |
| `python3 dev.py` | The web app and API, with retrieval in the API process. |
| `python3 dev.py --a2a` | The same app with retrieval delegated to a separate worker on port 9999. |
| `python3 dev.py --claude-code` | Claude Code with in-process retrieval. |

For an OpenAI-compatible model, copy [backend/.env.example](backend/.env.example) to `backend/.env`, set `OPENAI_API_KEY` and choose `OPENAI_MODEL` and `OPENAI_BASE_URL` for your provider. Start without `--claude-code`. With no model configured, **Source digest** searches an English phrase and collects linked excerpts for review.

The [backend guide](backend/README.md) covers separate API startup, streaming requests, PostgreSQL checkpoints and the tool-calling supervisor. To run the web app separately, run `npm ci` and `npm run dev` in `frontend/`.

## Follow a report from question to approval

1. **Plan.** A model turns the question into up to three English search queries. The report follows the language of the question.
2. **Retrieve.** Each query goes to English Wikipedia and Crossref. With A2A enabled, a worker receives the query via A2A 1.0 JSON-RPC and returns a structured source list. The coordinator merges duplicate URLs and assigns stable source numbers.
3. **Analyze.** In **Multi-agent** mode, independent analysts read different sets of excerpts in parallel. Each can cite only the sources assigned to that query. **Deep research** sends the evidence directly to the writer.
4. **Write and review.** The writer drafts a report from the excerpts and any cited notes. A separate reviewer can request one more search and one revision. Expand **Review comments** to see the requested changes. Revised reports go through review again.
5. **Decide.** **Approve & save** writes the report to `backend/.workspace/<thread-id>.md` and enables a Markdown download. **Reject** discards the draft. Each decision applies to a single draft. The report lists only cited sources. The sidebar retains all retrieved excerpts.

The model provider receives the question and evidence, including encyclopedia introductions and paper abstracts. Model calls use your configured account. Open the linked publications for methods and details beyond the excerpts.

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

Choose **Multi-agent**, open the first example and expand both analysts' notes to reproduce the screenshot. The demo uses the same workflow for every prompt and stores approved reports in a temporary directory.

## Tests

```sh
(cd backend && uv run --frozen --extra dev --extra a2a pytest)
(cd frontend && npm ci && npm run build)
```

The backend tests exercise the A2A client and worker, citation review, approval, rejection and report downloads with local fixtures.
