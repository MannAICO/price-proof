"""How often is the right kind of product among the first three? Compares search by words with search by meaning.

  cd backend && python ../eval/score_search.py                                 # by words only, no key needed
  cd backend && GEMINI_API_KEY=... DATABASE_URL=... python ../eval/score_search.py   # both

"easy" searches use common names. "meaning" searches describe a need in other words than the product list does.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from app import catalog  # noqa: E402

ai = catalog.build() >= 0 and bool(catalog.memory.on() and catalog.config.GEMINI_API_KEY)
for group, rows in json.loads(Path(__file__).with_name("searches.json").read_text()).items():
    for use in ([False, True] if ai else [False]):
        good, wrong = 0, []
        for q, want in rows:
            kinds = [h.kind for h in catalog.search(q, ai=use).items[:3]]
            hit = any(k in want.split("|") for k in kinds)
            good += hit
            if not hit:
                wrong.append((q, kinds[:1]))
        print(f"{group}, {'words and meaning' if use else 'words only'}: {good} of {len(rows)}", wrong)
