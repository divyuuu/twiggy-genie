# Twiggy Genie

A food ordering backend that AI assistants connect to over MCP (Model Context Protocol).

## What works now

| Endpoint | Auth | What it does |
|---|---|---|
| `GET /health` | None | Runs a real database query. Returns 200, or 503 if the database is unreachable |
| `/mcp` | `Authorization: Bearer <token>` | MCP server over stateless Streamable HTTP |

The MCP server has one tool, `ping`, which replies with the message it was sent. It is there to check the connection and the token.

- A missing or wrong token gets a 401.
- A request for a hostname that is not allowed gets a 421.
- The token is one shared secret set on the server. It does not identify a user.

The restaurant dataset is in `data/`. The server does not use it yet.

## Run it locally

You need Python 3.13 and a Postgres database. Run everything from `backend/`.

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
cp .env.example .env
```

Fill in `backend/.env`:

| Variable | Value |
|---|---|
| `DATABASE_URL` | Postgres connection string. For Supabase, use the Session pooler string, which works over IPv4 |
| `MCP_DEV_TOKEN` | At least 32 characters. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `EXTRA_ALLOWED_HOSTS` | Optional. Extra comma-separated hostnames that may serve `/mcp` |

Start the server:

```bash
uvicorn app.main:app --port 8000
```

Connections to a database on another machine always use TLS.

## Connect with MCP Inspector

```bash
npx -y @modelcontextprotocol/inspector@2.20.0 --cli --transport http \
  --server-url http://localhost:8000/mcp \
  --header "Authorization: Bearer YOUR_TOKEN" \
  --method tools/list --format json
```

## Run the tests

The tests start the real server and need a Postgres database. Do not use a production one.

```bash
export TEST_DATABASE_URL=postgresql://postgres:PASSWORD@localhost:5432/postgres
pytest
```

In PowerShell, set it with `$env:TEST_DATABASE_URL = "..."`.
