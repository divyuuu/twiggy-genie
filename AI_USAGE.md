# AI usage

## Server shell

Claude Code (Claude Opus 5.6) was used to:

- **Read the current MCP Python SDK, Supabase and Render docs.** SDK version 2 renamed its server class and moved its transport options, so older examples no longer work.
- **Write the first version of the FastAPI app, the MCP endpoint and the tests**, to get a deployable base quickly.
- **Run the checks:** the test suite against a local Postgres, and MCP Inspector against a local server and the deployed one.

One test was corrected along the way. The HTTP client refused to send an empty bearer token with a trailing space, so that case now uses Python's standard library client.
