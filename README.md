# LG Research

LG Research turns a question into a cited Markdown report. Follow the search in real time, inspect the excerpts behind each claim and decide whether to save the draft.

[Run locally](#run-locally) · [How it works](#how-it-works) · [Offline demo](#offline-demo)

## A live run on pumped storage

*How do two reservoirs help meet peak electricity demand, and what terrain favors pumped storage?*

For this Chinese-language question, an A2A worker searched English Wikipedia and Crossref. **Three analysts** read the results in parallel, covering the storage mechanism, reservoir cycling and site selection. The coordinator kept **11 distinct sources** after merging duplicate URLs.

The approved report cites **4 sources** using the original search numbers. Citation [9] links the explanation of peak demand to a specific plant, [Taum Sauk](https://en.wikipedia.org/wiki/Taum_Sauk_Hydroelectric_Power_Station).

[Read the Chinese report downloaded after approval](docs/pumped-storage.md) · [Inspect the saved report and analyst notes](docs/pumped-storage.png)

![Three analysts and the approved Chinese report on pumped storage, with citations to sources 1, 4, 5 and 9](docs/pumped-storage.png)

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

## How it works

**A2A** controls where retrieval runs. With `--a2a`, the [client](backend/app/a2a_client.py) sends queries over A2A 1.0 JSON-RPC to a [separate worker process](extras/a2a/server.py). Without it, the API searches the same providers directly.

**Multi-agent** controls how the [LangGraph workflow](backend/app/graphs/deep_research.py) reads the evidence. Each analyst is a separate call to the configured model and can cite only its assigned excerpts. **Deep research** skips these calls and sends the evidence directly to the writer.

```mermaid
sequenceDiagram
    participant U as Reader
    participant G as LangGraph
    participant W as A2A worker
    participant M as Model
    U->>G: Ask a question
    G->>M: Plan up to three English queries
    M-->>G: Search plan
    G->>W: Send each query
    W-->>G: Titles, URLs and excerpts
    G->>G: Merge duplicate URLs and number sources
    opt Multi-agent
        G->>M: Assign one analyst per result set in parallel
        M-->>G: Cited notes or insufficient evidence
    end
    G->>M: Write from excerpts and any notes
    M-->>G: Draft in the original language
    G->>M: Check the draft against the excerpts
    M-->>G: Decision and comments
    G-->>U: Show the draft once it passes review
    U->>G: Approve or reject this draft
    G-->>U: Offer a Markdown download on approval
```

The reviewer may request one follow-up search and one revision. Expand **Review comments** to see why. A revised draft goes through review again.

**Approve & save** writes `backend/.workspace/<thread-id>.md` and enables a Markdown download. **Reject** discards the draft. Each decision applies to a single draft. The report lists only cited sources. The sidebar retains all retrieved excerpts.

The model provider receives the question and evidence, including encyclopedia introductions and paper abstracts. Model calls use your configured account. Open the linked publications for methods and details beyond the excerpts.

## Offline demo

Try the review workflow without a model account. This demo uses a fixed solar-panel question, two sample sources and scripted responses. Launch these commands in separate terminals from the repository root.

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

![Offline demo showing two analysts and a solar-panel draft awaiting review](docs/report.png)

## Tests

```sh
(cd backend && uv run --locked --extra dev --extra a2a python -m pytest)
(cd frontend && npm ci && npm run build)
```

[CI](.github/workflows/ci.yml) runs the backend tests and builds the web app. Local fixtures exercise the A2A client and worker, citation review, approval, rejection and report downloads without a model key.
