# Twiggy Genie

A food ordering backend that AI assistants connect to over MCP (Model Context Protocol).

## Live server

- MCP endpoint: `https://twiggy-genie-980j.onrender.com/mcp`
- Health check: https://twiggy-genie-980j.onrender.com/health

It runs on Render, with Postgres on Supabase, both in Singapore. The server is on a free plan that sleeps when idle, so the first request can take about a minute.

## What works now

| Endpoint | Auth | What it does |
|---|---|---|
| `GET /health` | None | Runs a real database query. Returns 200, or 503 if the database is unreachable |
| `/mcp` | `Authorization: Bearer <token>` | MCP server over stateless Streamable HTTP |

The MCP server has one tool, `ping`, which replies with the message it was sent. It is there to check the connection and the token.

- A missing or wrong token gets a 401.
- A request for a hostname that is not allowed gets a 421.
- The MCP token is one shared secret set on the server. It does not identify a user, and the user tokens below do not work on `/mcp`.

The REST API has accounts, profiles, restaurant search and menus. It uses the dataset in `data/`: 120 restaurants and 3,000 dishes. It runs on the live server at `https://twiggy-genie-980j.onrender.com`.

| Endpoint | Auth | What it does |
|---|---|---|
| `POST /api/auth/signup`, `POST /api/auth/login` | None | Take an email and password, return `{"token": "..."}` |
| `POST /api/eval/token` | None | Creates a fresh test user with a ready profile, returns `{"token": "..."}` |
| `GET /api/profile`, `PUT /api/profile` | User token | Diet, allergens, budget and address |
| `GET /api/restaurants` | User token | Search, already limited to dishes this user can order |
| `GET /api/restaurants/{id}/menu` | User token | Full menu. Each dish has `orderable` and `blocked_reasons` |

Errors look like `{"error": {"code": "...", "message": "...", "hint": "..."}}`. Interactive API docs are at `/docs`.

### Get a test token and search

```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'

curl "http://localhost:8000/api/restaurants?max_price=300&min_spice=3" \
  -H "Authorization: Bearer USER_TOKEN"
```

- `diet` is `veg`, `jain`, `eggetarian` or `nonveg`. The other fields are optional.
- Common spellings work, such as `non-veg`, `Bangalore`, `milk` and `prawns`. "Nuts" blocks both peanuts and tree nuts.
- An allergen the data does not track, such as fish or sesame, is an error. It is never ignored.

### Search

Filters: `query`, `cuisine`, `veg_only`, `max_price`, `min_rating`, `max_eta_minutes`, `min_spice`, `max_spice`, `exclude_allergens` (repeatable) and `limit`. A misspelt filter is an error.

Diet, allergens, city, closed restaurants and `veg_only` are never relaxed. When nothing matches, `no_results` says which filter is in the way and lists the closest safe dishes, each with the filters it misses.

Restaurant descriptions in the dataset are untrusted, and some contain prompt injections. No endpoint returns them. Results have our own `about` line instead.

### Delivery time

ETA = preparation time + travel time, rounded up. Travel time is the straight-line distance at 25 km/h.

The user's location comes from the browser, or from looking up their area, city and PIN code with [Nominatim](https://nominatim.org/). The street address is never sent. If the lookup fails, or the result is more than 30 km from the city centre, we use the city centre and set `eta_is_approximate`. Test users are always at the city centre.

Address lookup data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

## Assumptions

- Users order only from restaurants in their own city. Menus from other cities are visible, without an ETA.
- `is_open` decides whether a restaurant takes orders. `open_hours` is for information only.
- A test user without a city is in Bengaluru.
- `min_rating` and `max_price` in search apply to the restaurant's rating and to each dish's price.
- Couriers travel at 25 km/h.
- User tokens last 30 days.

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
| `JWT_SECRET` | Signs user tokens. At least 32 characters, different from `MCP_DEV_TOKEN` |
| `NOMINATIM_URL` | Optional. Another address lookup server, or empty to turn lookups off |
| `EXTRA_ALLOWED_HOSTS` | Optional. Extra comma-separated hostnames that may serve `/mcp` |

Create the tables and load the dataset. Both commands are safe to repeat:

```bash
alembic upgrade head
python -m app.seed
```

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

For the live server, use `https://twiggy-genie-980j.onrender.com/mcp` as the server URL.

## Run the tests

The tests start the real server and need a Postgres database on your own machine. They create tables and users in it, so give them their own database. They never call Nominatim.

```bash
createdb -h localhost -U postgres genie_test
export TEST_DATABASE_URL=postgresql://postgres:PASSWORD@localhost:5432/genie_test
pytest
```

In PowerShell, set it with `$env:TEST_DATABASE_URL = "..."`.
