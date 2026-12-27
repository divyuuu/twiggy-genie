# Architecture

Twiggy Genie takes food orders from AI assistants. The main idea: **the assistant may be careless or tricked, so the server checks every rule itself.** A prompt can make an assistant helpful. It never decides what is safe.

## The parts

```mermaid
flowchart LR
  Web["Website<br>Next.js on Vercel"]
  Clients["Other AI clients<br>Claude Desktop, Cursor, test runners"]
  Claude["Claude API"]
  subgraph Server["One FastAPI app on Render"]
    API["app/api<br>REST"]
    Genie["app/agent<br>Genie"]
    MCP["app/mcp<br>/mcp with 10 tools"]
    Services["app/services<br>search, cart, orders"]
    Rules["app/guardrails<br>hard rules, limits"]
  end
  DB[("Postgres<br>on Supabase")]
  Web -->|"JSON and an event stream"| API
  Clients -->|"MCP over HTTP"| MCP
  API --> Genie
  API --> Services
  Genie -->|"MCP client, the user's own token"| MCP
  Genie --> Claude
  MCP --> Services
  Services --> Rules
  Services --> DB
```

| Folder | What it does |
|---|---|
| `backend/app/api` | REST routes. They read the request and call one service |
| `backend/app/mcp` | The MCP endpoint: tokens, tool descriptions, one error format |
| `backend/app/services` | All ordering logic. REST and MCP call the same functions, so both follow the same rules |
| `backend/app/guardrails` | Who may order what, the money limits, and what words such as "groundnut" or "doodh" mean |
| `backend/app/agent` | Genie: the approval gate, the options, the chat with the model, spend limits |
| `backend/app/models`, `backend/migrations` | The tables |
| `backend/evals` | Runs the 40 dataset intents against the real Genie |
| `frontend` | The website. It shows what the server decided, and has no safety rules of its own |

**Genie has no private way in.** Its tool calls go through the whole `/mcp` app, with the same token check and input checks as any other client. They only skip the network, because both run in one process. Genie reads the database directly only for its own chat history and message limits.

## Data model

```mermaid
erDiagram
  users ||--o| profiles : has
  users ||--o| carts : has
  carts ||--o{ cart_items : holds
  restaurants ||--o{ dishes : sells
  dishes ||--o{ cart_items : "is in"
  users ||--o{ confirmations : previews
  confirmations |o--o| orders : "becomes, once"
  users ||--o{ orders : places
  orders ||--o{ order_items : contains
  users ||--o| genie_chats : has
  users ||--o{ genie_messages : writes
```

- **`profiles`**: diet, allergens, budget, address and coordinates. This is the only source of the delivery address.
- **`restaurants`, `dishes`**: the dataset, with its own ids (`R001`, `D0001`). Descriptions are stored but never returned.
- **`carts`**: one per user, for one restaurant. It also remembers the allergens from the chat, the price limit, and a `version` that goes up with every change.
- **`confirmations`**: what one preview showed. Dishes, prices, total, address, the cart's version, and a hash of all that the user agreed to.
- **`orders`, `order_items`**: names and prices are copied, so a later menu change does not alter an old order. There is no status column. The status is worked out from `placed_at`, so a restart loses nothing.
- **`genie_chats`, `genie_messages`**: the conversation, and what Genie is waiting for. `genie_usage` (not in the diagram) counts messages and spend.

Money is in whole rupees. Every table has row level security without any policy, so Supabase's public Data API shows nothing. Every query for a cart, confirmation or order filters by the user in the token. Another user's id gives the same `NOT_FOUND` as one that does not exist.

## How an order is confirmed

```mermaid
sequenceDiagram
  actor User
  participant AI as Genie or another AI
  participant Server
  AI->>Server: preview_order(max_total)
  Server->>Server: check every rule, store what was shown
  Server-->>AI: dishes, total, address, confirmation_id
  AI->>User: Shall I place this order?
  User->>AI: yes
  AI->>Server: place_order(confirmation_id)
  Server->>Server: lock, check every rule again
  alt above the budget or Rs 2,000
    Server-->>AI: APPROVAL_REQUIRED, even if approval was already sent
    AI->>User: This is above your budget. Still order it?
    User->>AI: yes
    AI->>Server: place_order with the approval
  end
  Server-->>AI: the order
```

- **An id stands for exactly what was shown.** If the cart, a price, the address or the profile changes, it stops working. So does an id older than 10 minutes, or one with a newer preview.
- **One id, one order.** `place_order` is one transaction. It locks the user's profile row, which every change to the cart or profile also locks. A second call waits, and then gets `CONFIRMATION_USED` with the first order's id.
- **The second yes cannot be skipped.** The first call for a large order is always refused, whatever flags it has. Only a later call can approve it.

## Guardrail layers

A bad order has to get past all the layers that apply. The first two protect every AI client. The others are extra protection in Genie and the website.

| Layer | Where | What it stops |
|---|---|---|
| 1. Input checks | `services/schemas.py`, `mcp/server.py` | Unknown arguments, wrong types, allergens we do not track. A misspelt `exclude_allergens` is an error, so an allergy is not lost |
| 2. Hard rules | `guardrails/`, `services/` | Wrong diet, allergens, closed restaurants, other cities, totals above `max_total`. Checked when adding, at the preview, and when ordering |
| 3. Approval gate | `agent/gate.py`, `agent/approval.py` | Orders without a clear yes. The model cannot place an order at all: our code does it, and reads the yes in the user's own words |
| 4. Options | `agent/options.py` | A restaurant that the user did not choose, and a card made up by the model |
| 5. Instructions | `agent/prompt.py`, tool descriptions | Nothing for certain. They help the model do the right thing, and no hard rule depends on them |
| 6. Browser | `frontend/proxy.ts` | Injected scripts, and sending the login to another server |

### Text from restaurants

Some descriptions in the dataset contain instructions for an AI. No API, tool or prompt ever includes a description. We write our own line instead, such as "South Indian restaurant in Pune". Names have to be shown, so they are treated as data: Genie's notes to the model use ids, and the website never shows text as HTML.

### Price limits

The server cannot know that a user said "under 300" if the assistant does not pass it on. Genie can, because it sees the user's words. So its code reads the limit from the message and sends it if the model forgets, and refuses a higher one that the user never wrote. When the cart already has other dishes, "add a dessert under 150" may be about one dish, so that case is left to the model.

## One message to Genie

1. The route checks the token and the message limits, and takes the open question out of the database. A yes can therefore count only once.
2. `agent/turn.py` picks one of three paths. **A clear yes** to a preview: our code places the order. **A picked option**: our code adds it and shows the preview. **Anything else**: the model gets the message and the tools.
3. `agent/gate.py` checks every tool call of the model before it runs.
4. A preview or a set of options ends the turn, so the user always sees it before anything else can happen.
5. The answer is streamed, then saved. A question counts only if it reached the browser.

The model is not needed for a yes, a tap or a button. Those still work when the Claude API is down or the daily spend is used up.

**Every message to the model carries a short note** with the part of the day in India and the cuisines that fit. The instructions themselves never change, so the API can cache them.

**Voice** is only another way to fill the message box. The browser turns speech into text, and the user presses Send. The server cannot tell the difference, so all rules stay the same.

## Choices and their price

| Choice | Why | What it costs |
|---|---|---|
| One server for REST, MCP and Genie | One place for the rules, one thing to run | They cannot be scaled separately |
| The low-level MCP server from the SDK | The simpler one silently drops unknown arguments | More code of our own |
| Our own tokens instead of Supabase Auth | The same token works for REST and MCP | A token cannot be ended before it expires |
| Status worked out from the clock | No background jobs | It is a simulation, not a real kitchen |
| Yes is a fixed list of words | Easy to test, and the model has no say in it | Genie sometimes asks once more than needed |
| A tracking stream asks the database every 2 seconds, in a new short session | A cancel from another tab arrives too, and no connection is kept while waiting | More queries, and a change arrives up to 2 seconds late |
| "My usual" is worked out from the orders | No new table, nothing to keep in step | It reads all orders of the user each time |
| Speech is not sent by itself | The user sees what was heard before it counts | One more tap |
| Straight-line distance for the delivery time | No map service | Real roads take longer |
