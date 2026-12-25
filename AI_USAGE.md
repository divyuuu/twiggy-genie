# AI usage

## Server shell

Claude Code (Claude Opus 5.6) was used to:

- **Read the current MCP Python SDK, Supabase and Render docs.** SDK version 2 renamed its server class and moved its transport options, so older examples no longer work.
- **Write the first version of the FastAPI app, the MCP endpoint and the tests**, to get a deployable base quickly.
- **Run the checks:** the test suite against a local Postgres, and MCP Inspector against a local server and the deployed one.

One test was corrected along the way. The HTTP client refused to send an empty bearer token with a trailing space, so that case now uses Python's standard library client.

## Data, accounts and search

Claude Code (Claude Opus 5.6) was used to:

- **Read the current Nominatim, Supabase, Alembic and Argon2 docs.** Nominatim's policy asks apps not to send personal data, so only the area, city and PIN code are looked up.
- **Write the tests first, then the code.** Expected search results and ETAs are worked out from the files in `data/`, without using the app's own rules.
- **Run the server and check one real address lookup.** This showed that the HTTP client was logging the user's area and PIN code. A test now covers it.

The first version of one search test was wrong. It expected price to be why Mumbai has no safe dessert under 150, but the data has no open dessert restaurant there. The expectation was corrected, and a separate price case was added.
