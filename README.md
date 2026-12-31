# PriceProof

**Find the shop where you'll really pay less.**

1. **One photo in, the cheapest shop out.** Add a photo or type a name. PriceProof finds the product and compares the
   shops that sell it, with delivery and the price for 1 kg when pack sizes differ.
2. **Is the discount real?** A shop says 50% off, but how many other shops charge the same today? The app counts them.
3. **See who is selling.** Well-known shops are marked, and new or unusually cheap ones say "check first".
4. **Not sure what to buy?** Ask the helper in the chat. It suggests one real product and explains why.

**Live demo:** https://price-proof-0fdi.onrender.com (free plan: the first visit after a quiet spell can take up to a
minute to wake up). The search and the example need no sign-in.

| The main page | A result (made-up example) |
|---|---|
| ![Main page](docs/screenshots/home.png) | ![Result](docs/screenshots/find.png) |

## The problem

The same product costs very different amounts in different shops. Delivery is added late, a 500 g pack looks cheaper than a
1 kg one, and "50% off" is often just the price everybody charges. Checking ten shops by hand takes too long.

## Our own product search

People don't always know a product's name. Google Shopping isn't asked until the product is clear, which also saves the
small free number of shop searches.

- **By words** ([catalog.py](backend/app/catalog.py)): BM25 written in plain Python, with suggestions while typing and help
  for slips like "protien powdr". It uses no AI and works for everyone.
- **By meaning (RAG):** the search and the products are turned into Gemini embeddings and compared in PostgreSQL with
  pgvector. "White flakes falling from my hair" finds dandruff shampoo.
- **Both lists are merged** with reciprocal rank fusion. If Gemini or the database is down, the search by words still answers.
- **The list** is [catalog.txt](backend/app/catalog.txt): about 390 products with everyday words, and no prices. The owner
  can add more on the owner page.
- **Where the AI is off:** Google's free plan can't be offered in the EEA, Switzerland and the UK. Visitors from there, or
  from an unknown country, get the search by words.

| 50 searches written before testing: is the right kind of product in the first three? | By words only | With meaning |
|---|---|---|
| 25 common names ("chai patti", "beard trimer") | 25 of 25 | not measured |
| 25 needs described in other words ("my phone dies before evening") | 1 of 25 | **22 of 25** |

Measured on the live site on 30 December 2026. The other three got no suggestion, so the app asks the shops. Two of the 25
common names failed at first and the word search was fixed for them, so that 25 is not an independent score. The searches
are in [eval/searches.json](eval/searches.json).

## The shopping helper (chat)

"I want a protein powder under ₹3,000, I'm a beginner." The helper asks at most one question, looks in real shops and
suggests one product ([chat.py](backend/app/chat.py)).

![The helper next to the results, with made-up shop data](docs/screenshots/chat.png)

| Agent (CrewAI) | Job |
|---|---|
| **Listener** | Understands the wish. Products from our own list are given to it as context (RAG). |
| **Adviser** | Chooses one product, only from what the shops sell today. |
| **Judge** | Checks the choice and can change it. |

- **The AI never writes a price.** Prices, shops and discounts are added by plain Python from the shop data. If the AI's
  reason has a number that isn't in the data, or a promise like "definitely", the reason is thrown away.
- **A budget is a budget.** If the shops ask more than the search list said, the app moves to another product, or says that nothing fits.
- **Other choices.** Up to three more products from other brands, cheapest first. They come from the same search, so they cost nothing.
- **It suggests, it doesn't sell.** People buy on the shop's own site. It says when a shop isn't well known.
- **A new wish replaces the old one.** Plain Python checks it: after a paneer search, "milk 500 ml" must search for milk.
- **It only talks about shopping.** Medicines, weapons and similar things get a fixed answer.
- "How the AI team chose" shows what each agent did. Nothing from the chat is saved by this app.
- In the EEA, Switzerland and the UK, visitors see an example chat, because the free AI plan isn't allowed there.

## Photo marks

Take a photo in a shop. The app marks the name, the pack size, the MRP and the price tag on the photo, and then says which is
cheaper, the shop or the internet ([scan.py](backend/app/scan.py), [Photo.tsx](frontend/src/Photo.tsx)).

![The marks on a drawn example packet](docs/screenshots/photo.png)

- **One photo, then the answer.** The app reads the front of the packet, searches the shops and opens the cheapest one. Nothing
  else to press.
- **It asks when it isn't sure.** Plain Python decides if one result is clearly the product (`clear` in
  [find.py](backend/app/find.py)). If not, you choose from the list. A wrong product is worse than one more tap.
- **Easy to correct.** "Not right? Change it" shows the marks on your photo. Tap one to change it, and search again.
- **Your shop against the internet.** Type the shop's price if it wasn't on the photo.
- **A price needs proof.** Gemini must also give the words around a price. If the number isn't in those words, it is dropped.
- **Only the same pack size is compared.** The MRP of a 1 kg packet is never set against a 500 g price.
- The photo is made smaller in the browser, which also removes the place where it was taken.
- Photos need no code where Google's free AI plan is allowed, up to a daily number (`PUBLIC_PHOTOS`). Elsewhere they need one.
- How often Gemini reads real packets correctly is not measured yet.

## Finding the cheapest shop

- **Gemini reads the photo.** A full product name that you type goes to the shops without any AI.
- **SerpApi searches Google Shopping.** You pick the exact product (a photo picks it for you when it's clear), and it lists the shops that sell that one.
- **Plain Python compares them** ([find.py](backend/app/find.py)): it adds delivery, and uses the price for 1 kg when one
  shop sells 1 kg and another 2 kg.
- **One product, one row.** Google can list the same product once for every shop or city. The app joins them and keeps every
  shop in the comparison. Combo packs come after the single pack.
- **Grocery prices belong to a city.** If the shop's link names one, the app shows it: "Price for Jabalpur".
- **Other grocery shops.** Google Shopping leaves out many grocery prices, so for food the app links to the search pages of BigBasket, Blinkit and JioMart. It doesn't read their prices.
- **Pick your pack size.** Each size (500 g, 1 kg, 2 kg...) has its own cheapest shop.
- **Import shops don't set the usual price.** Desertcart and Ubuy can ask five times as much, which made fair prices look fake.
- **Some prices can't win:** shops that sell mainly to businesses, out of stock, used, or less than half the usual price (it may be fake or a different size).
- **The discount check:** a claimed discount is compared with what at least three other shops charge today for the same size.
  "Says 50% off, but all 4 other shops charge about the same or less." It uses only today's prices, so it can't show what
  the shop charged last month ([find.py](backend/app/find.py), `deals`).
- **The cheapest shop isn't always the best one to trust.** Next to each shop the app shows facts: is it a well-known shop,
  when was its web address registered (from the public register, RDAP), and is its price far below the others? If the
  cheapest shop needs a second look, it also shows the cheapest well-known one. It never says a shop is safe or fake,
  because it can't know that ([trust.py](backend/app/trust.py)).
- A case, another size, or a Pro Max when you asked for a Pro is kept apart from the matches.
- The same search within three hours doesn't use the free limit again.

## How it works

```mermaid
flowchart LR
  T[Typed words] --> S[Our own search<br/>words + meaning]
  P[Product photo] --> G[Gemini<br/>reads the packet]
  C[Chat] --> L[Listener agent]
  D[(Neon PostgreSQL<br/>pgvector)] --- S
  S -- products as context --> L
  S & G & L --> A[SerpApi<br/>Google Shopping]
  A --> V[Adviser and Judge agents]
  A --> K[Plain Python<br/>delivery, pack size, discount, seller]
  V --> K
  K --> W[Cheapest shop]
```

| Part | Tools |
|---|---|
| Search by meaning (RAG) | Gemini embeddings, PostgreSQL + pgvector (Neon) |
| Agents | CrewAI: three agents |
| AI model | Gemini API with checked JSON answers |
| Shop prices | SerpApi (Google Shopping) |
| Backend | Python, FastAPI, Pydantic |
| Website | React, TypeScript, Vite |
| Quality | pytest, GitHub Actions, Docker, Render |

### Decisions worth explaining

- **The AI chooses, plain code calculates.** A model can get sums wrong or make up a price. Python doesn't, and it can be
  tested.
- **Two searches instead of one.** Search by words is fast, free and good with names. Search by meaning is good with needs.
  Together they cover each other's weak side.
- **Our own list comes before Google.** It costs no shop search, and there are only 250 free ones a month.
- **The country decides if the AI is on.** When the country isn't known, the AI stays off.

The automated tests use a pretend Gemini and a pretend SerpApi, so they prove the code, not the model or the real search
results.

## Privacy

- Photos and chats are used in memory and **never saved** by this app.
- They go to Google's Gemini. On the free plan, Google may use them to improve its products and people may read them, so the
  app asks you not to send personal details.
- Google's terms don't allow the free plan for apps offered to users in the EEA, Switzerland or the UK. The chat and the
  search by meaning are off there, and photos need an access code there.
- SerpApi gets only the search words.

## Run it

```bash
docker compose up --build        # then open http://localhost:8000 (the example needs no key)
```

For the chat, photos and search by meaning, get a key from [Google AI Studio](https://aistudio.google.com/) and put it in `.env`
(see [.env.example](.env.example)). For shop prices, add a key from [SerpApi](https://serpapi.com/). The AI parts also need to know
the visitor's country, which Cloudflare adds on Render, so they stay off on your own computer.

```bash
cd backend && pip install -r requirements-dev.txt && pytest -q      # 192 tests
python ../eval/score_search.py                                       # how good the search is
```

## Limits

- It shows what Google Shopping lists, not every shop, and those prices can be a little old. It doesn't know bank card offers.
- The product list is small and was written with AI help, so a few names may be old models.
- The discount check knows only today's prices.
- SerpApi's free plan has 250 searches a month. One comparison uses two. Visitors can type a name without a code, but share
  a small daily number (`PUBLIC_SEARCHES`). One chat suggestion uses two as well.

## Similar projects

Comparing prices isn't a new idea, and shopping chatbots exist too. Keepa checks discounts with old prices. PriceProof compares a
discount with what other shops charge today, shows facts about the seller, and says how the AI team chose.

## Author

Mann Makwana. Portfolio project. Not connected to any shop.
