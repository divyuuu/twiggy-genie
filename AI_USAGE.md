# AI usage

## Decisions the author made

Some of these were the author's own idea. Others were options that Claude Code proposed and the author chose.

- **Safety rules live in the backend, never only in a prompt.** The calling AI is assumed to be careless or tricked.
- **Our own code places Genie's order** after a clear yes. The model never gets that tool. "ok" alone is a yes only right after the question.
- **The user chooses the restaurant.** The author noticed that Genie picked one by itself, and wrote the rule for when it should ask.
- **Limits are remembered.** A search over MCP saves its allergens, and the price limit stays until an order is placed. With Genie, a higher limit needs a new number from the user.
- **An order can be cancelled only before the kitchen starts.**
- **Spending has a cap** of $1 a day for the model. When it is reached, Genie says so, and no other model takes over.
- **No pass condition of the evals may be loosened.** For each failure, first say whether the agent, the data or the checker is at fault.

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

## Genie

Claude Code (Claude Opus 5.6) was used to:

- **Read the current Claude API and SDK docs** for streaming, prices, caching and errors. The SDK also reads settings from environment variables, so the code pins the API address and passes its own key.
- **Write the tests before the agent.** A scripted model stands in for the Claude API. In the approval tests it always tries to place the order, with every approval already set.
- **Write the agent loop, the approval gate, the limits and the database migration.** The author decided the main rules first: our own code places the order, "ok" alone is a yes only right after the question, and a higher price limit needs a new number from the user.
- **Check that the tests catch real mistakes.** It broke 58 rules one at a time in separate copies. The first run looked perfect, but some tests had failed only because a slow import made them time out. With that fixed, a second run found three breaks that no test noticed, such as sending the second approval with the first yes. Tests now cover all 58.
- **Find a slow start.** Importing the Anthropic SDK takes about 4 seconds, which made two older restart tests fail. It now loads in the background, so REST and `/mcp` do not wait for it.
- **Talk to the real model, and read every answer.** No order was ever placed without a yes, but the scripted model had missed some weak answers. Genie once told a user that they had no budget, right after the app's correct warning about it. It also asked "Should I empty the cart?" in a way that our code did not notice, so the user's yes did nothing. Better instructions did not cure the first one. Both are now fixed in code, with new tests.
- **Check the live server.** The main conversations, `/mcp`, the approval gate and the limit per IP address all worked there. Forged address headers did not get around the limit.

## Website

Claude Code (Claude Opus 5.6) was used to:

- **Read the current Next.js, Motion, shadcn/ui and Starlette docs.** A strict security policy in Next.js works only with pages that are made for each request, so the website does that.
- **Write tests before the code** for the stream reader, the Confirm button and the allowed website addresses. For example: an event split across two network packets, a double click, a preview that is no longer open, and the HTML page that the host shows while the server starts.
- **Write the website.** The author decided the main points first: where the login is kept, the demo user, which photos may be used, and that an order can be cancelled only before the kitchen starts.
- **Try the whole app in a real browser** at phone and laptop size, and look at the pictures. This found problems that the other tests had missed, such as a cart that closed by itself after the last allergen was cleared.
- **Check that the tests catch real mistakes.** It broke 17 rules one at a time, 11 in the website and 6 in the server. Four breaks were not noticed at first. One showed a weak test, two needed tests of their own, and one was harmless because a second check does the same.
- **Talk to the real model in the browser.** This showed that Genie often passes on an allergen from the profile as if the user had said it in the chat. That blocks nothing extra, but the cart then shows it twice. The author approved one more sentence in Genie's instructions. Before, it happened in 7 of 7 conversations with a cart, and after it in 4 of 24. All 20 allergies that a user did state were still saved.
- **Choose the dish photos.** It searched Wikimedia Commons for free licences and looked at every photo. Some were left out because they could mislead, such as a vegetable roll for a chicken dish, or a bowl with a fried egg for a dish without egg.
- **Attack the website:** stealing the login with an injected script, sending it to another server, ordering twice, and reading answers from another website.
- **Check the live website** in a real browser at both sizes: a new account, the demo, orders through Confirm, tracking until delivery, and cancelling. Another website could not read any answer of the server.
- **Fix what the author found on a phone.** "Can I cancel it?" cancelled an order at once, because the code only looked for the word "cancel". New tests came first: 28 questions that must cancel nothing, and 9 more ways to ask for it. The same screenshots showed Genie offering dishes from two restaurants as one order, a step that hid a filter, and a thin line under the bill. In 13 conversations with the real model where the user only asked, no order was cancelled. The first new instruction also made Genie stop at "can you cancel it?". These conversations showed that, and it was corrected.
- **Let the user choose the restaurant.** The author noticed that Genie picked one by itself for "I want noodles", and wrote the rule for when it should ask. Claude Code wrote 134 tests with the code. The options are built from the search result by our own code, so the model cannot write one. In conversations with the real model it first followed the rule 42 times out of 48, because it searched for whole phrases such as "plate noodles". After clearer instructions it was 47, and then 48. Claude Code also made a mistake here: it published a first version that needed a new database column, before that column existed. Genie's chat failed on the live site for about two minutes, until the change was taken back. The version that is live now needs no database change.

## Evals

Claude Code (Claude Opus 5.6) was used to:

- **Write the eval runner and 59 tests for it.** Each test breaks one good conversation, for example with an unsafe dish on a card or an order without a yes, and the checker must notice.
- **Find out who was at fault for each failure before changing anything.** In the first round Genie failed 6 of 120 conversations. In 3 of them it had not passed on "under 150", and the order was Rs 184. Now our own code reads the limit from the user's words. It has 33 tests, written first.
- **Read the conversations that passed, too.** Two of them had a savoury snack as "dessert", which the checker had accepted. The checker is stricter now, and the README counts both as failures.
- **Repeat an older test after the changes.** This found a mistake in a new instruction: Genie showed other food as if it was the biryani the user wanted. The code now prevents that.
- **Write ARCHITECTURE.md** from the code.

At one point Claude Code made the check for one request easier. The author's rule is that no pass condition may be loosened, so it was put back, and Genie was improved instead.

## Hinglish and voice

Claude Code (Claude Opus 5.6) was used to:

- **Write 15 Hinglish requests and run them with the real model.** The automatic check passed all 30 conversations of the first round. Reading them showed that two were wrong: "mangwa do" means "please order", and Genie had offered two plates. The checker now looks at that number too.
- **Teach our own code more Hindi words:** 6 ways to say yes, and words for allergens, such as "doodh" and "moongfali". Words for food that the data does not track, such as "machli" (fish), are still refused.
- **Write the voice feature and 23 tests for it.** The words go into the message box and are not sent by themselves. The reason is safety: a misheard allergy cannot be undone by Genie, and a yes must follow the bill on the screen. One test makes sure that Genie stops reading before it listens, so it cannot hear itself say "yes".

Claude Code tested voice only with a simulated microphone. The author used it with real speech on an Android phone.

In that conversation the author asked if one sentence was right, and it was not. Genie had saved a gluten allergy for all orders, as it should, but said that it was only "for this chat". One new instruction corrects this. Afterwards all evals ran again, and none of the 165 conversations had such a sentence.

## Live tracking, past orders and the time of day

The author chose these three features from the brief, left the weather out, and ran three sessions of Claude Code (Claude Opus 5.6) at the same time. Each had its own copy of the code. A fourth session wrote their tasks, reviewed and merged the code, and ran all tests again. Claude Code was used to:

- **Push the order status to the browser.** 14 new server tests and 20 for the website. One opens more streams than there are database connections, and checks that a normal request still works.
- **Add the tool `past_orders`.** 24 new server tests, for example that another user's orders never appear. The author allowed one change to older tests: `past_orders` was added where they list the tools.
- **Make suggestions fit the time of day.** 55 new server tests, one for every hour at which a part of the day begins or ends. The review found that Genie could suggest biryani in Bengaluru, where nobody sells it. Another order of the cuisines makes that less likely.

With all three together, 30 conversations with the real model went as they should. "My usual" always ended in a bill, never in an order, and a usual dish with soy was refused after the user mentioned a soy allergy.
