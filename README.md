# PriceProof

**Find the shop where you'll really pay less.**

1. **One photo in, the cheapest shop out.** Add a photo or type a name. PriceProof finds the product and compares the
   shops that sell it, with delivery and the price for 1 kg when pack sizes differ.
2. **Is the discount real?** A shop says 50% off, but how many other shops charge the same today? The app counts them.
3. **See who is selling.** Well-known shops are marked, and new or unusually cheap ones say "check first".

There is also a separate page, [/offers](https://price-proof-0fdi.onrender.com/offers), that compares **card offers** on
screenshots of two or three shops and marks **every number on your own screenshot**. When it isn't sure, it says so.

**Live demo:** https://price-proof-0fdi.onrender.com (free plan: the first visit after a quiet spell can take up to a
minute to wake up). The examples need no sign-in.

| The main page | A result (made-up example) |
|---|---|
| ![Main page](docs/screenshots/home.png) | ![Result](docs/screenshots/find.png) |

| Compare every way of paying |
|---|
| ![Result](docs/screenshots/result.png) |

## The problem

Shops show a "lowest price", but it often needs one special card, leaves out a small fee, or counts cashback that comes
months later. On a real phone page, "Lowest price for you" was ₹1,57,900 for a visitor who wasn't even signed in. With
UPI, the price was ₹1,65,199.

AI can read such a page, but it can also misread a number, and a wrong price is worse than no price.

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
- **It suggests, it doesn't sell.** People buy on the shop's own site. It says when a shop isn't well known.
- **It only talks about shopping.** Medicines, weapons and similar things get a fixed answer.
- "How the AI team chose" shows what each agent did. Nothing from the chat is saved by this app.
- In the EEA, Switzerland and the UK, visitors see an example chat, because the free AI plan isn't allowed there.

## Finding the cheapest shop

- **Gemini reads the photo** (brand, product, size). Typing the name uses no AI at all.
- **SerpApi searches Google Shopping.** You pick the exact product, and it lists the shops that sell that one.
- **Plain Python compares them** ([find.py](backend/app/find.py)): it adds delivery, and uses the price for 1 kg when one
  shop sells 1 kg and another 2 kg.
- **Pick your pack size.** Each size (500 g, 1 kg, 2 kg...) has its own cheapest shop.
- **Some prices can't win:** out of stock, used, or less than half the usual price (it may be fake or a different size).
- **The discount check:** a claimed discount is compared with what at least three other shops charge today for the same size.
  "Says 50% off, but all 4 other shops charge about the same or less." It uses only today's prices, so it can't show what
  the shop charged last month ([find.py](backend/app/find.py), `deals`).
- **The cheapest shop isn't always the best one to trust.** Next to each shop the app shows facts: is it a well-known shop,
  when was its web address registered (from the public register, RDAP), and is its price far below the others? If the
  cheapest shop needs a second look, it also shows the cheapest well-known one. It never says a shop is safe or fake,
  because it can't know that ([trust.py](backend/app/trust.py)).
- A case, another size, or a Pro Max when you asked for a Pro is kept apart from the matches.
- The same search within three hours doesn't use the free limit again.

## What it does with screenshots

1. **Reads the screenshots.** Gemini finds the price, delivery, small fees, and each offer with its conditions.
2. **Proves every number.** A second reader (Tesseract OCR) must find the same number on the picture. If both agree, it
   is marked yellow. If not, it is marked orange, **and no winner is named from it**.
3. **Compares every way of paying at once.** The cheapest shop can be different for UPI and for an SBI card.
4. **Explains what it didn't use:** "Exchange your old phone: you need an old item to give in exchange".
5. **Keeps cashback apart.** You see it, but it isn't taken off today's price.
6. **Refuses unfair comparisons.** Pro and Pro Max, or 256 GB and 512 GB, are not the same product.
7. **Lets you correct it.** Change a number and everything is worked out again.
8. **Learns.** Corrected offers are saved as text in a vector database and shown to the AI the next time it sees a
   similar offer.

| A misread number is caught (orange) | Two different phones: no comparison |
|---|---|
| ![Caught](docs/screenshots/caught.png) | ![Different](docs/screenshots/different.png) |

## How it works

```mermaid
flowchart LR
  U[Screenshots] --> O[Tesseract OCR<br/>every word and its place]
  O -- lines that look like offers --> M[(pgvector<br/>approved corrections)]
  M -- similar examples --> G
  U --> G[Gemini<br/>price, fees, offers]
  U -. optional .-> C[CrewAI team<br/>Reader, Matcher, Checker]
  M -.-> C
  G & C --> P{Proof check<br/>do both readers agree?}
  O --> P
  P --> T[Price table<br/>plain Python]
  T --> W[Result with boxes]
  W -- correction, after the owner approves it --> M
```

| Part | Tools |
|---|---|
| Reading | Gemini API (images in, checked JSON out), Tesseract OCR, OpenCV |
| Shop search | SerpApi (Google Shopping) |
| Agents | CrewAI: three agents, optional |
| Memory (RAG) | PostgreSQL + pgvector, Gemini embeddings |
| Backend | Python, FastAPI, Pydantic |
| Website | React, TypeScript, Vite |
| Quality | pytest, GitHub Actions, Docker, Render |

### Decisions worth explaining

- **The AI reads, plain code calculates.** A model can get sums wrong. Python doesn't, and it can be tested.
- **Two readers of different kinds.** Gemini understands meaning but gives no proof. OCR understands nothing but knows
  exactly where each word is.
- **The ₹ trap.** Tesseract doesn't know ₹ and often reads **₹7,000 as 27,000**. Just ignoring the first digit would
  also "prove" a real 27,000 that the AI misread as 7,000. So the app looks at the shape of the first character, and
  counts the digits in the picture ([proof.py](backend/app/proof.py)).
- **RAG only where it helps.** There are few documents here, so there's nothing to search in the usual way. The vector
  database is used to find *earlier corrections with a similar meaning*.
- **Strangers can't teach it wrong things.** A correction is used only after the owner approves it at `/review`.
- **The team is a choice, not the default.** It needs three model calls instead of one.

## How good is it?

**The proof check**, on 50 made-up screenshots that weren't used while building it (`eval/`):

| Test | Result |
|---|---|
| Right numbers found in the right place | **261 of 267 (97.8%)** |
| Wrong numbers caught (a digit changed, lost, added or swapped) | **234 of 236 (99.2%)** |
| Same or different product | 25 of 25 pairs |

This is the hard version: the app wasn't told where to look. The screenshots are drawn by `eval/make_shots.py` in
invented shops, five fonts and four currencies, so they're cleaner than some real pages. The product check was given the
right product details.

**How well Gemini reads, and whether the CrewAI team is better than one call, is not measured yet.** The test for it is
ready: `eval/score_reader.py`. The automated tests use a pretend Gemini and a
pretend SerpApi, so they prove the code, not the model or the real search results.

## Privacy

- Screenshots are read in memory and **never saved**. Card numbers are never asked for.
- They are sent to Google's Gemini. On the free plan, Google may use them to improve its products and people may read
  them, so the app asks you to hide personal details first.
- Google's terms don't allow the free plan for apps offered to users in the EEA, Switzerland or the UK. So on a public
  site, uploads need an access code, and the examples never call Gemini.
- A photo goes to Gemini too. Only the product name goes to SerpApi.
- Only the words of a corrected offer are saved. Text with phone numbers, emails or long numbers is refused.

## Run it

```bash
docker compose up --build        # then open http://localhost:8000 (the examples need no key)
```

To read your own screenshots, get a key from [Google AI Studio](https://aistudio.google.com/) and put it in `.env`
(see [.env.example](.env.example)). For the shop search, add a key from [SerpApi](https://serpapi.com/).

```bash
cd backend && pip install -r requirements-dev.txt && pytest -q      # 147 tests; needs Tesseract
python eval/make_shots.py final 31 && python eval/score_proof.py final      # the proof score; needs Playwright
GEMINI_API_KEY=... python eval/score_reader.py eval/final --pairs 10 [--team]
```

## Limits

- It knows only what is on the screenshot. Bank offers can have hidden rules, such as one use for each card.
- Long product pages may need the price and the offers in one screenshot.
- OCR is set up for English pages. Other languages need another Tesseract language pack.
- The shop search shows what Google Shopping lists, not every shop, and those prices can be a little old. It doesn't know
  card offers: that's what the screenshots are for.
- SerpApi's free plan has 250 searches a month. One comparison uses two. Visitors can type a name without a code, but share
  a small daily number (`PUBLIC_SEARCHES`). Photos and screenshots need the code.

## Similar projects

Searching shops for the lowest price is common. Finding the best price for your card isn't a new idea. [Hidden Best Price](https://github.com/akshaygoel7/hidden-best-price)
works it out from typed offer text, and [YaarCard](https://yaarcard.com) picks your best card on Amazon and Flipkart.
PriceProof adds screenshots as input, all ways of paying in one table, and proof for each number.

## Author

Mann Makwana. Portfolio project. Not connected to any shop or bank.
