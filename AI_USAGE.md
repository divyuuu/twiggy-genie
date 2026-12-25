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

## Carts, orders and safety rules

Claude Code (Claude Opus 5.6) was used to:

- **Write 162 tests before the code.** All of them failed first, and none was changed while the code was written.
- **Write the cart, preview, order, tracking and cancel code, and the database migration**, to match those tests.
- **Check that the tests catch real mistakes.** It broke 16 safety rules one at a time in a separate copy, such as removing the lock that stops double orders. At least one test failed each time.
- **Look for ways around the rules.** For example, an id from before the user said "under 300" could still have placed a bigger order. Now a new preview cancels the earlier ones, and a test covers it.
- **Show where a blocked allergen came from, and let the user clear one from chat.** This added 26 tests. Two of them check that no MCP tool can do the clearing.

The double-order test holds two real requests inside Postgres at the same moment, because requests that only start together often miss each other.

## MCP tools

Claude Code (Claude Opus 5.6) was used to:

- **Check the MCP Python SDK docs and its installed code.** The SDK's usual server class ignores unknown arguments, so a misspelt `exclude_allergens` would lose an allergy without an error. The docs do not mention this. The nine tools use the low-level server class instead, and check arguments with the same models as REST.
- **Write the tests first.** The new tests call the running server through the official MCP client. The REST tests for carts, orders, search and menus also run again through the tools, so both ways in must behave the same.
- **Find a gap in how allergies are remembered.** An AI could search without peanuts and later add a peanut dish. The author decided that a search over MCP should save its allergens, and that a list with one unknown allergen should still save the others.
- **Check that the tests catch real mistakes.** It broke 52 rules one at a time in separate copies, and a test failed each time. Two of the first failures had an unrelated cause: the code already refuses to read a restaurant description. Those two were repeated with that protection removed as well, and the tests for leaked text caught both.
- **Attack the server through a real client.** This led to two fixes and to the README section on what the server cannot prevent. The author then chose two more: remembering the user's price limit, and accepting everyday allergy words and health phrases, such as "cashew" and "lactose intolerant".
- **Place, track and cancel an order on the live server** through the official MCP client. The author also tested it by hand in MCP Inspector and Cursor.
