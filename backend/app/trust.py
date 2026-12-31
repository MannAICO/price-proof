"""Facts about a shop that help a person decide. The app never says a shop is safe or fake: it can't know that.

Three facts: is it on our own list of big shops, how old is its web address, and is its price far below the others?
The age comes from RDAP, the public register of web addresses. Only the registry servers below are ever contacted.
"""
from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import httpx

BIG = set("""amazon.in amazon.com amazon.co.uk amazon.ca amazon.com.au amazon.ae flipkart.com croma.com reliancedigital.in jiomart.com tatacliq.com
myntra.com ajio.com nykaa.com nykaaman.com nykaafashion.com meesho.com snapdeal.com healthkart.com muscleblaze.com apollopharmacy.in apollo247.com 1mg.com netmeds.com bigbasket.com zepto.com zeptonow.com
blinkit.com vijaysales.com decathlon.in decathlon.com firstcry.com pepperfry.com apple.com samsung.com mi.com walmart.com walmart.ca target.com bestbuy.com
bestbuy.ca costco.com ebay.com ebay.co.uk ebay.com.au newegg.com argos.co.uk currys.co.uk johnlewis.com boots.com tesco.com jbhifi.com.au kmart.com.au
woolworths.com.au noon.com carrefouruae.com sharafdg.com kartwise.example""".split())
NAMES = {"amazon.in", "amazon.com", "amazon", "flipkart", "croma", "reliance digital", "jiomart", "tata cliq", "tata cliq luxury", "myntra", "ajio", "nykaa",
         "healthkart", "muscleblaze", "apollo247", "apollo pharmacy", "tata 1mg", "netmeds", "bigbasket", "zepto", "blinkit", "vijay sales", "decathlon", "walmart", "target",
         "best buy", "costco", "argos", "currys", "john lewis", "jb hi-fi", "noon"}
HOSTED = {"myshopify.com", "wixsite.com", "blogspot.com", "wordpress.com", "square.site", "mydukaan.io", "github.io", "business.site"}     # the age is the service's, not the shop's

REGISTRY = {"in": "https://rdap.nixiregistry.in/rdap/", "com": "https://rdap.verisign.com/com/v1/", "net": "https://rdap.verisign.com/net/v1/",
            "org": "https://rdap.publicinterestregistry.org/rdap/", "uk": "https://rdap.nominet.uk/uk/", "au": "https://rdap.cctld.au/rdap/",
            "ca": "https://rdap.ca.fury.ca/rdap/", "shop": "https://rdap.gmoregistry.net/rdap/", "xyz": "https://rdap.centralnic.com/xyz/",
            "club": "https://rdap.nic.club/", "vip": "https://rdap.nic.vip/", "top": "https://rdap.zdnsgtld.com/top/",
            **{t: "https://rdap.radix.host/rdap/" for t in ("store", "online", "site", "tech", "website", "fun")},
            **{t: "https://rdap.identitydigital.services/rdap/" for t in ("ai", "life", "live", "world", "fitness", "info", "sale", "shopping", "deals")}}
_SECOND = {"co", "com", "net", "org", "gen", "firm", "ind", "ac"}
SITE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){1,3}[a-z]{2,20}$")
KEEP = 7 * 86400
_cache: dict[str, tuple[float, Optional[date]]] = {}
_lock = threading.Lock()


def site_of(link: str) -> str:
    """https://www.shop.co.in/p/1 is shop.co.in. Empty when the link doesn't go to a shop."""
    m = re.match(r"https://([\w.-]+)(?=[/?#]|$)", link)                     # amazon.in@evil.com is not Amazon
    host = m[1].lower() if m else ""
    if not SITE.match(host) or host.endswith("google.com"):
        return ""
    parts = host.split(".")
    n = 3 if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in _SECOND else 2
    site = ".".join(parts[-n:])
    return "" if site in HOSTED else site


def big(shop: str, site: str) -> bool:
    """The address decides when we have it, because anyone can call a shop 'Amazon'."""
    name = re.sub(r"\s+official(\s+store)?$", "", shop.strip().lower())
    return site in BIG if site else name in NAMES or name in BIG              # Google calls some shops "bigbasket.com"


def since(site: str) -> Optional[date]:
    """The day this web address was registered, or None when the register doesn't say."""
    if site == "fitbasket.example":                                          # the made-up example
        return date.today() - timedelta(days=70)
    base = REGISTRY.get(site.rsplit(".", 1)[-1])
    if not base or not SITE.match(site):
        return None
    with _lock:
        if site in _cache and time.monotonic() - _cache[site][0] < KEEP:
            return _cache[site][1]
    try:
        r = httpx.get(f"{base}domain/{site}", timeout=6, headers={"Accept": "application/rdap+json"})
        if r.status_code not in (200, 404):
            return None                                                      # busy: try again next time
        when = next((e.get("eventDate") for e in r.json().get("events") or [] if e.get("eventAction") == "registration"), None) if r.status_code == 200 else None
        day = datetime.fromisoformat(str(when).replace("Z", "+00:00")).date() if when else None
    except (httpx.HTTPError, ValueError, AttributeError, TypeError):
        return None
    if day and day > datetime.now(timezone.utc).date():
        day = None
    with _lock:
        if len(_cache) > 2000:
            _cache.clear()
        _cache[site] = (time.monotonic(), day)
    return day


def ages(sites: list[str]) -> dict[str, Optional[date]]:
    todo = list(dict.fromkeys(sites))[:15]
    with ThreadPoolExecutor(6) as pool:
        return dict(zip(todo, pool.map(since, todo)))
