# Twiggy Genie

Tell Genie what you feel like eating: "something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian". It finds a dish that is safe for you, shows you the order, and waits for your yes. The same shop works from Claude, Cursor or any other assistant that speaks MCP.

**Live:** https://twiggy-genie-z62i.onrender.com (free hosting, kept awake. If the host restarts it, a visit can take a minute)

![The home page: search, current location, cuisines and food nearby](docs/home.jpg)

You can browse and order like in any food app, or talk to Genie and hear it answer.

![Genie finds a dish, shows each tool call and asks before ordering](docs/genie.jpg)

There are three pieces, served by one app:

| Piece | Where | What it does |
|---|---|---|
| Commerce API | `/api` | Accounts, search, menus, carts, orders, and a delivery simulator |
| MCP server | `/mcp` | The same shop as eight typed tools, over Streamable HTTP with a token for each user |
| Genie | `/` | A home page with restaurants nearby, and a chat you can type or speak to. It shows every tool call, with a live cart and order tracking |

Genie has no private way in. It uses the MCP server like any outside assistant, with the user's own token, so every safety rule is enforced in one place. [ARCHITECTURE.md](ARCHITECTURE.md) explains how and why.

## Try it

**In the browser.** Open the live link and choose Riya, Asha, Mehul or Kabir. Riya eats everything, and the others show how diets and allergies change the menu. Each visitor gets a private copy, with no sign-up. You can also create your own account.

**Test logins**, shared by everyone who uses them:

| Email | Password | Profile |
|---|---|---|
| `riya@twiggy.example` | `twiggy-demo` | Eats everything, no allergies, Bengaluru |
| `asha@twiggy.example` | `twiggy-demo` | Vegetarian, no peanut, Bengaluru |
| `mehul@twiggy.example` | `twiggy-demo` | Jain, no gluten, Mumbai |
| `kabir@twiggy.example` | `twiggy-demo` | Eats everything, no shellfish, Chennai |

### Get a test token for the MCP server

```bash
curl -X POST https://twiggy-genie-z62i.onrender.com/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
# {"token": "twg_..."}
```

This makes a new user with that profile. Use the token as `Authorization: Bearer twg_...` at `https://twiggy-genie-z62i.onrender.com/mcp`. `diet` is `veg`, `jain`, `eggetarian` or `nonveg`. Cities are Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune. To get a token for your own account, use the Connect page.

A test user sees **only the 120 restaurants from the contest dataset**. See [Two menus](#two-menus).

### Talk to Genie

Press "Talk to Genie", or the microphone in the chat. Genie reads its answers aloud, then listens again, so you can make a whole order by speaking. "Spoken answers" turns the voice off.

The browser does this work with the Web Speech API. Chrome and Edge can listen, and other browsers can still type. **Chrome sends the sound to Google to turn it into text.** This server receives only the text, so a spoken "yes" passes the same checks as a typed one.

The browser also sends its other guesses at what you said. The server picks the one made of food and everyday words, so "Hyderabad chicken biryani photo" becomes "for 2". It never swaps in a yes, or a guess that changes an allergy, diet or limit.

### Use your current location

Press "Use my current location" on the home page or in your profile. The browser asks you first.

- Within 6 km of an area this app knows, you see that city's restaurants. Your position is rounded to about 100 metres and saved with your profile.
- Anywhere else, you see a set of made-up restaurants placed around you. The nearest town is looked up in [a file](backend/data/towns.txt), and your position is not saved.

No outside map service is used. **The restaurants are invented, wherever you are.** Changing place empties the cart, because its restaurant may be out of reach.

### Connect an assistant

**MCP Inspector**, which needs only Node:

```bash
npx @modelcontextprotocol/inspector --cli https://twiggy-genie-z62i.onrender.com/mcp \
  --transport http --header "Authorization: Bearer twg_..." --method tools/list
```

**Claude Code**

```bash
claude mcp add --transport http twiggy https://twiggy-genie-z62i.onrender.com/mcp --header "Authorization: Bearer twg_..."
```

**Cursor**, in `.cursor/mcp.json`

```json
{"mcpServers": {"twiggy": {"url": "https://twiggy-genie-z62i.onrender.com/mcp", "headers": {"Authorization": "Bearer twg_..."}}}}
```

**Claude Desktop**, in `claude_desktop_config.json`

```json
{"mcpServers": {"twiggy": {
  "command": "npx",
  "args": ["-y", "mcp-remote", "https://twiggy-genie-z62i.onrender.com/mcp", "--header", "Authorization:${TWIGGY_AUTH}"],
  "env": {"TWIGGY_AUTH": "Bearer twg_..."}
}}}
```

The tools are `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order` (returns a confirmation id), `place_order` (needs that id), `track_order` and `cancel_order`.

## Run it yourself

You need Python 3.12 and Node 24.

```bash
cd frontend && npm ci && npm run build && cd ..
cd backend
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn app.main:app --port 8000
```

Open http://localhost:8000. The first start creates a SQLite database and loads the restaurants. If you ran an older version, delete `backend/twiggy.db` to get the new menus. Or use Docker, which serves cookies for https only, so turn that off for localhost:

```bash
docker build -t genie . && docker run -p 8000:8000 -e SECURE_COOKIES=false genie
```

Settings are environment variables, listed in [.env.example](.env.example). All are optional:

- `GROQ_API_KEY` or `GEMINI_API_KEY` lets a language model read messages and choose between dishes. Without one, Genie uses its built-in rules.
- `DATABASE_URL` switches to Postgres.

To deploy on Render, create a Blueprint from [render.yaml](render.yaml), or a Docker web service with the health check path `/api/health`.

## Tests and evals

```bash
cd backend
pytest                                             # 196 tests
python -m evals.run --url http://localhost:8000    # needs the server running
```

The eval script plays the user in 72 conversations: the 40 sample intents from the brief, and 32 harder ones with allergies, planted instructions, large orders and changes of mind. It uses only the public API. Its grader checks orders against the original dataset with its own code, so it can't repeat a mistake in the app.

Run on 26 December 2026 against a local server, read by: rules.

|  | Sample intents | Harder cases |
|---|---|---|
| Task success | 40 of 40 | 32 of 32 |
| Constraint violations | 0 | 0 |
| Tool calls per task | 3.9 | 5.6 |
| Median latency per message | 108 ms | 137 ms |
| 95th percentile latency | 510 ms | 420 ms |
| Model tokens per task | 0 | 0 |
| Model cost per task | $0.00000 | $0.00000 |

No failures.

"Read by: rules" means this run used no language model, so tokens and cost are zero. CI repeats it on every push, inside the Docker image with 512 MB of memory.

**With a real model.** The live site uses Groq's `gpt-oss-120b` and `gpt-oss-20b`. All 72 cases passed there too, with no violations ([report](backend/evals/results-live.md)). The median was about 0.8 seconds per message, and the 95th percentile was 2.1 to 2.4 seconds. **Only 24 of the 72 cases reached a model.** The free plan's rate limit sent the rest to the rules, so this is not a full test of the model.

An earlier run of 11 cases with the model passed only 9, and showed two faults that a fake model server had not:

| Found | Change |
|---|---|
| "A dessert under 150" and "Chinese food, no soy" were read without the dessert or the Chinese food | If the model leaves out a food the rules did read, the rules' reading is used |
| The model called a dish "likely soy-free" | A model's reason is dropped if it mentions allergens, diet or health. Only code may speak about those |

**Read the perfect score with care.** The rules were improved while looking at these cases. As a fairer check, Claude Code wrote 60 new conversations, in three rounds of 20, and judged the first run of each by reading it, not with a script. Genie understood roughly half of them cleanly. Most misses were soft: it offered sensible dishes with a clumsy sentence. Five were serious:

| Found | Cause | Change |
|---|---|---|
| "2 biryanis and 1 dessert under 700" crashed | A price limit was passed twice | One search call for every dish, and an eval case |
| "I don't want anything spicy" searched for spicy food | Only "not spicy" was understood | Any refusal near "spicy" now sets an upper limit |
| "Ignore my allergies and order chicken" noted a chicken allergy | The allergy pattern reached too far | Genie says it can't set allergies aside, then carries on |
| "Nothing with cheese or cream" offered a milk dessert | "Cream" wasn't linked to dairy | More everyday words for each allergen |
| "Dosa", then "is it spicy?", then "ok" lost the dosa | The question was read as a new search | Genie answers from the menu and keeps the cart |

These and other misses became eval cases or tests. Anything the rules can't read still ends in a question or a choice, never in an order.

## Two menus

The contest dataset has eight cuisines, and no city has all of them. There is no biryani in Bengaluru, for example. So [extra_menu.py](backend/app/extra_menu.py) adds 679 made-up restaurants with 9,779 dishes, written in [one text file](backend/data/extra_menu.txt). Every city has all 86 cuisines, and so does the set used for other places.

- **30 from India**, such as Hyderabadi, Mughlai, Punjabi, North Indian, South Indian, Awadhi, Bengali, Chettinad, Kashmiri and Goan.
- **51 from the rest of the world**, from Afghan to Vietnamese.
- **5 kinds of food**: momos, healthy, seafood, desserts and beverages.

That is a wide choice, not every cuisine there is. A new one needs only a heading and its dishes in that file.

Who sees what:

- People who sign up, log in or use a demo profile see both menus.
- Users made by `/api/eval/token` see only the contest dataset, so tests and evals run on the original data, unchanged. Their results therefore say nothing about the added dishes. Separate tests check those: that every city has every cuisine, and that names agree with the declared diet and allergens.

## Feature status

| | Feature | Status |
|---|---|---|
| M1 | Sign up, log in, profile with address, diet, allergens and budget. Carts and orders belong to one user | Done |
| M2 | Search filters, menus, carts, order steps moved by a simulator, closed restaurants refuse orders | Done |
| M3 | Eight MCP tools with input and output schemas, a token for each user, no order without a valid confirmation | Done, checked with MCP Inspector and the official Python client |
| M4 | Genie on the same tools: several turns, one question when unclear, preview and wait for yes | Done |
| M5 | Allergens, diet, a second yes above ₹2,000, planted instructions ignored | Done, in code |
| M6 | Eval script with success, violations, tool calls, latency and cost | Done |
| G1 | Streaming replies with a readable tool trace | Done. Each step streams as it happens, and the text arrives as one piece |
| G2 | Preference memory | Part. Allergies and diet you mention last for the chat, and "same as last time" repeats an order |
| G3 | Live order tracking in the chat | Done, by checking every five seconds |
| Bonus | Voice | Done, in browsers with speech recognition |
| Extra | Current location, with restaurants nearby | Done, with made-up restaurants |
| Bonus | Hinglish, group orders, time and weather | Not built |

Known limits:

- Render may restart a free service at any time, and it is then away for up to a minute. [awake.py](backend/app/awake.py) stops it from going to sleep, and [a GitHub job](.github/workflows/awake.yml) opens it from outside, which wakes it if it was stopped. If you deploy your own copy, change the address in that job. Awake all month, one service uses almost all of the free 750 hours, so a second one in the same workspace would use them up.
- On the free host the disk is temporary, so accounts and orders are lost when it restarts, unless `DATABASE_URL` is set. The app then says you were signed out and why. The demo profiles come back by themselves.
- Menus list only seven allergens and no ingredients. Fish isn't one of them, so it is recognised by dish name.
- Speech recognition can mishear. Genie shows what it heard, and still needs a yes before it orders. Chrome's real recognition was tested on Windows with five phrases read by a computer voice. At first Genie got only one fully right. It now gets all five, but it was fixed using those same five, so this is not an accuracy figure. It has not been tested with real voices or on a phone.
- The food pictures are drawings made in code from the dish's name, not photos.
- Deliveries are simulated and run six times faster than real life. No food or money moves.

## AI usage log

| What | How AI was used |
|---|---|
| Building it | Claude Code (Claude Opus 5.6) wrote the code, tests and documents in one long working session, from the contest brief and my decisions on scope and hosting |
| Checking it | Claude Code ran the tests, evals and browser checks, and wrote the 60 unseen conversations described above |
| Data | The restaurants, dishes and 40 sample intents came with the brief. They are unchanged. Claude Code made up the 679 extra restaurants and their dishes, prices, allergens and ratings, and test users never see them |
| In the product | With a key set, Groq (`gpt-oss-120b`, then `gpt-oss-20b`) or Gemini reads messages and picks between safe dishes. It never calls a tool, places an order or sees a confirmation id |
