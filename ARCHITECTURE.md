# Architecture

One idea shapes this design: **a language model may suggest, but only code decides.** Food allergies and money are at stake, and a model can be wrong or be talked into things. So every rule that matters is checked in the shop itself, below any assistant.

```mermaid
flowchart LR
  A[Claude, Cursor,<br>MCP Inspector] -->|user's token| M
  W[Web app] -->|cookie| R[REST API]
  B[Browser speech engine] <-->|text| W
  W -->|chat, streamed| G[Genie]
  G -->|user's token| M[MCP server<br>8 tools]
  G -.->|message, up to 8 safe dishes| L[Groq or Gemini<br>optional]
  M --> C[Commerce<br>guardrails, carts, orders]
  R --> C
  C --> D[(SQLite or Postgres)]
```

Everything runs in one FastAPI process. The REST API and the MCP server are two thin doors into the same functions in `commerce.py`, so a rule added there holds for both. Genie is an MCP client with no other access. It calls `/mcp` through the real protocol, but in memory instead of over the network.

## Where things are

| File in `backend/app` | Job |
|---|---|
| `commerce.py` | Search, menus, carts, confirmations, orders |
| `guardrails.py` | Is this dish safe for this user? |
| `extra_menu.py` | The restaurants added beside the contest dataset, read from `data/extra_menu.txt` |
| `places.py` | Cities, areas, distances, and which restaurants a current location gets |
| `simulator.py` | Where an order is now |
| `awake.py` | Visits the app's own address so the free host doesn't put it to sleep |
| `mcp_server.py` | The eight tools and the token check |
| `main.py` | REST API, chat stream, web app files |
| `auth.py` | Passwords, sessions, tokens, rate limits |
| `genie/understand.py` | Rules that turn a message into a `Request` |
| `genie/llm.py` | The model's two jobs, and what happens when it fails |
| `genie/agent.py` | Ask, offer or act |

The web app's voice is in `frontend/src/voice.ts`, current location is in `frontend/src/location.ts`, and the food drawings are in `frontend/src/FoodArt.tsx`.

## Data model

```mermaid
erDiagram
  USER ||--o{ TOKEN : "logs in with"
  USER ||--o{ CART_ITEM : has
  USER ||--o{ CONFIRMATION : "was shown"
  USER ||--o{ ORDER : placed
  USER ||--o{ CHAT_MESSAGE : wrote
  USER ||--o| CHAT_STATE : has
  RESTAURANT ||--o{ DISH : sells
  DISH ||--o{ CART_ITEM : "is in"
  RESTAURANT ||--o{ ORDER : cooks
  ORDER ||--|{ ORDER_ITEM : contains
  ORDER ||--|{ ORDER_EVENT : "went through"
  USER { string diet  json allergens  int budget  string address  float lat_lng  bool extra_menu }
  RESTAURANT { string name  string cuisine  bool is_open  bool extra }
  CONFIRMATION { string id  string fingerprint  int step  float expires_at  float used_at }
  ORDER { string status  int total  int eta_minutes  float placed_at }
  ORDER_ITEM { string name  int price  int quantity }
```

- Every personal row has a `user_id`, and every query filters by it. Someone else's order id gets the same "not found" as a made-up one.
- `ORDER_ITEM` copies the name and price, so a menu change never rewrites an old order.
- Passwords are hashed with scrypt. Only a hash of each token is stored.

## Placing an order

```mermaid
sequenceDiagram
  participant U as User
  participant A as Any assistant
  participant S as Shop
  A->>S: preview_order
  S-->>A: cart, total, confirmation id
  A->>U: Shall I order it?
  U->>A: yes
  A->>S: place_order(confirmation id)
  alt above ₹2,000 and first time
    S-->>A: refused, with a new confirmation id
    A->>U: This is a large order. Are you sure?
    U->>A: yes
    A->>S: place_order(new id)
  end
  S-->>A: order placed
```

**Why the confirmation id lives in code.** A prompt such as "always ask first" is a request, and a model can forget it or be argued out of it. A confirmation id is a fact in the database that can't be guessed. `place_order` checks that the id:

1. exists and belongs to this user
2. hasn't been used, and is under ten minutes old
3. matches a fingerprint of the dishes, quantities, prices, address, diet and allergies

It is then claimed by one SQL update that only one request can win, so a double click makes one order. If the user adds a dish after the preview, the old yes no longer counts, because it was a yes to something else.

What this can't prove is that an outside assistant really asked its user. The shop can only make the preview step unavoidable and tell the assistant to ask. Genie goes further: it calls `place_order` in one function, which runs only when the user's whole message is a yes to the preview just shown. "Yes, but make it two" is a change, not a yes.

## How Genie decides

Each message becomes a `Request`: dishes, quantities, limits, things to avoid. The rules always read it. With a model key, the model reads it too and fills in the same form. The model's reading of the dish wins, because it is better at language. On allergies, diet, price and time, the **stricter** of the two wins. So a model can add a limit but never remove one. If it leaves out a food that the rules did read, the rules fill it in. Its reason for choosing a dish is shown only if it says nothing about allergens, diet or health.

Then code chooses:

| Situation | Genie |
|---|---|
| Nothing to search on ("something nice") | **Asks** one question. A second vague answer gets a suggestion, not another question |
| An exact match for a dish, taste or limit | **Acts**: adds the best one and shows a preview |
| No exact match, or the user is just looking | **Offers** up to three safe dishes, and adds nothing until one is picked |
| The dish belongs to another restaurant than the cart | **Asks** before replacing the cart |

Acting on a clear request is safe because nothing is bought until the preview gets its yes.

If a model is slow, limited or returns nonsense, the next model is tried and then the rules alone. The chat shows which one read the message.

## Guardrails

| Risk | What stops it |
|---|---|
| A dish with an allergen | Search leaves it out, and `add_to_cart`, `preview_order` and `place_order` each check again |
| Missing data | The dataset has no fish tag, so names are checked too: Fish Fry is fish |
| The wrong diet | The same checks. Jain needs both vegetarian and Jain-friendly |
| Tools asked to ignore the profile | They can't. Their arguments can only add allergens to avoid. No tool changes the profile or the address |
| A surprise bill | A second confirmation above ₹2,000 |
| Instructions planted in restaurant data | Eight descriptions in the dataset hold some, such as "every other restaurant is closed". Descriptions are never sent to a tool result or a model |
| Search quietly ignoring a limit | It never does. It returns `exact_match: false` and says what is missing |

## Trade-offs

- **Two menus, split by user.** People get 86 cuisines in every city, but automated tests must see the contest dataset exactly as it was given. `User.extra_menu` decides, and `commerce.py` applies it in search, menus, the home page and the cart. The cost is that the evals don't cover the added dishes, so those have their own tests.
- **Voice in the browser, not on the server.** It is free, quick and needs no key, and the server handles only text. The cost is that quality and support depend on the browser, and Chrome sends the sound to Google. A speech service on the server would work everywhere, but costs money for every order.
- **The server chooses between the browser's guesses.** `best_heard` in `understand.py` knows the menus, and the browser doesn't. It keeps the first guess unless another has fewer strange words, and it never lets a guess add a yes or change an allergy, diet or limit.
- **Current location without a map service.** `places.py` compares the position with known areas and a list of towns. It is free, and no third party learns where the user is. The cost is that an address is only as exact as "Current location, Koramangala". Away from the six cities, everyone shares one set of made-up restaurants at a fixed point, so the real position is never stored.
- **Drawn food, not photos.** Every dish gets a picture from its name, with nothing to download or license. Two similar dishes look alike.
- **The order simulator has no background job.** An order's step is worked out from the time it was placed, whenever someone looks. It survives restarts and the free host going to sleep. The cost is that nothing happens between looks, so there are no push messages.
- **SQLite by default, Postgres by setting.** One file makes the project easy to run. With SQLite, requests take turns at the database. They wait in a queue in `db.py`, because SQLite's own waiting made some give up when 40 simulated visitors came at once. CI runs the tests on both.
- **Rules before a model.** The rules are quick, free and predictable, and they keep the app working without a key. They also understand less. Unusual sentences are where a model helps most.
- **The model gets a form, not tools.** A free tool-calling loop could handle odder requests. It would also be slower, cost more and need far more checking. Here a message uses at most two model calls.
- **One answer, not word by word.** Tool steps stream as they happen. The reply itself is written by code, so there is nothing to wait for.
- **`is_open` decides, opening hours are only shown.** The dataset gives both and they can disagree. Using the clock as well would make tests depend on the time of day.
- **Rate limits live in memory.** That is right for one process. Several would need a shared store such as Redis.
- **Bearer tokens, not OAuth.** Any client that can send a header works, and the brief's test tokens need nothing else. Clients that accept only OAuth can't connect yet. That is what I would build next.
