# A2A research worker

The `research_notes` skill accepts a text query and searches English Wikipedia and Crossref. It returns a `sources` artifact containing titles, URLs and excerpts. The worker needs network access to the search providers and runs without a model key.

Start the worker from the backend directory using the shared lockfile.

```sh
cd backend
uv sync --frozen --extra dev --extra a2a
uv run --no-sync python ../extras/a2a/server.py
```

Set `A2A_RESEARCH_URL=http://127.0.0.1:9999/` in `backend/.env` and restart the API. Both `deep_research` and the supervisor's research agent will send queries to this endpoint. Team analysts read the returned excerpts. The reviewer can send a follow-up query through the same worker. Leave the URL blank for local search.

The worker allows two Wikipedia searches at once. It queues Crossref searches separately to respect [Crossref's public request limits](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/). Each provider gets a 29-second deadline including queue time and one retry for transient failures. If one provider fails, the worker still returns evidence from the other.

## Probe the worker

```sh
curl -s http://127.0.0.1:9999/.well-known/agent-card.json

curl -s http://127.0.0.1:9999/ \
  -H 'Content-Type: application/json' -H 'A2A-Version: 1.0' \
  -d '{
    "jsonrpc": "2.0",
    "id": "research-1",
    "method": "SendMessage",
    "params": {
      "message": {
        "messageId": "query-1",
        "role": "ROLE_USER",
        "parts": [{"text": "solar photovoltaics"}]
      }
    }
  }'
```

A completed task exposes `result.task.artifacts[0].parts[0].data.sources`. The client checks the response ID, completion status and source URLs. The worker uses in-memory task storage. Run it on loopback. Configure its listening port with `A2A_PORT`.
