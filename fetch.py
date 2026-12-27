"""Collect this week's offers from the public kaufDA leaflets into site/offers.json."""
import datetime as dt
import json
import pathlib
import re
import sys
import time
import urllib.request

LAT, LNG = "52.4833", "13.531"  # area of postcode 10318
SHOPS = [  # order = priority
    ("Lidl", "Lidl"),
    ("EDEKA", "Edeka"),
    ("Netto (Hund)", "Netto-Supermarkt"),
    ("Netto Marken-Discount", "Netto-Marken-Discount"),
    ("Kaufland", "Kaufland"),
]
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"

# Products bought often. Matched against name and brand.
FAVOURITES = re.compile(
    r"paprika|petersilie|tomate|milch\b|banane|möhre|knoblauch|spinat|baguette|ciabatta|"
    r"hähnchen|birne|gurke|\beier\b|freilandeier|trauben|thunfisch|kichererbse|ayran|kefir|"
    r"skyr|buko|champignon|zitrone|wraps|pita|avocado|mango|suppengrün|oliven|brötchen|"
    r"pepsi|coca|7up|kiwi", re.I)

# Pork filter. Goes by name and description, so it cannot be complete.
PORK = re.compile(
    r"schwein|bacon|speck|\bmett|mettwurst|kassel|kassler|eisbein|haxe|spare ?rib|"
    r"schinken|salami|mortadella|leberwurst|bockwurst|bratwurst|fleischwurst|jagdwurst|"
    r"wiener|würstchen|knacker|kabanos|cabanos|cervelat|chorizo|serrano|prosciutto|"
    r"bresaola|cevapcici|frikadelle|leberkäse|sülze|pulled pork|gelatine", re.I)
NOT_PORK = re.compile(r"hähnchen|geflügel|puten|truthahn|\brind|vegan|vegetar|lamm|fisch|lachs", re.I)
CERTAIN_PORK = re.compile(r"schwein|pork|gelatine|hackfleisch gemischt|hot.?dog|meica|"
                          r"fruchtgummi|haribo|trolli|salami(?!.*(?:geflügel|rind|puten))", re.I)


def get(url) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (offer list)"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read().decode("utf-8")
        except OSError:
            if attempt == 2:
                raise
            time.sleep(5)
    raise RuntimeError("unreachable")


def brochures(slug, day):
    """Ids of the retailer's leaflets that are valid on the given day."""
    html = get(f"https://www.kaufda.de/Geschaefte/{slug}")
    block = re.search(r'id="sale-structured-data"[^>]*>(.*?)</script>', html, re.S)
    found = []
    for event in json.loads(block[1])["itemListElement"] if block else []:
        match = re.search(UUID, event.get("image", ""))
        if match and event["startDate"][:10] <= day <= event["endDate"][:10]:
            found.append(match[0])
    return list(dict.fromkeys(found))


def is_pork(text):
    if CERTAIN_PORK.search(text):
        return True
    return bool(PORK.search(text)) and not NOT_PORK.search(text)


def local_day(stamp, hours):
    """Calendar day in Germany for a UTC timestamp from the API."""
    moment = dt.datetime.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S")
    return (moment + dt.timedelta(hours=hours)).date().isoformat()


def parse(content, shop):
    products = content.get("products") or []
    deals = {}
    for deal in content.get("deals") or []:
        if deal.get("min"):
            deals.setdefault(deal["type"], deal)
    sale = deals.get("SALES_PRICE")
    app = deals.get("SPECIAL_PRICE")
    best = app or sale
    if not products or not best or not content.get("image"):
        return None
    first = products[0]
    name = first.get("name") or ""
    brand = first.get("brandName") or ""
    desc = " ".join(d.get("paragraph", "") for d in first.get("description") or [])
    every_name = " ".join(f'{p.get("brandName") or ""} {p.get("name") or ""}' for p in products)
    if is_pork(f"{every_name} {desc}"):
        return None
    old = deals.get("RECOMMENDED_RETAIL_PRICE") or deals.get("REGULAR_PRICE")
    if app and sale and not old:
        old = sale
    old_price = old["min"] if old and old["min"] > best["min"] else None
    categories = [c.get("name") for c in first.get("categoryPaths") or []]
    validity = (content.get("publicationProfiles") or [{}])[0].get("validity") or {}
    return {
        "id": content["id"],
        "shop": shop,
        "name": name,
        "brand": brand,
        "desc": desc[:160],
        "img": content["image"],
        "price": best["min"],
        "from_price": best["max"] != best["min"],
        "app": bool(app),
        "without_app": sale["min"] if app and sale else None,
        "old": old_price,
        "off": round(100 - 100 * best["min"] / old_price) if old_price else 0,
        "unit": best.get("priceByBaseUnit") or "",
        "start": local_day(validity["startDate"], 2) if validity.get("startDate") else "",
        "end": local_day(validity["endDate"], 1) if validity.get("endDate") else "",
        "food": "Lebensmittel und Getränke" in categories,
        "fav": bool(FAVOURITES.search(f"{brand} {name}")),
    }


def main():
    today = dt.date.today()
    # On Sunday show the week that starts tomorrow.
    day = (today + dt.timedelta(days=1 if today.weekday() == 6 else 0)).isoformat()
    offers, counts = {}, {}
    for shop, slug in SHOPS:
        for brochure in brochures(slug, day):
            url = (f"https://content-viewer-be.kaufda.de/v1/brochures/{brochure}/pages"
                   f"?partner=kaufda_web&brochureKey=&lat={LAT}&lng={LNG}")
            for page in json.loads(get(url)).get("contents", []):
                for entry in page.get("offers") or []:
                    offer = parse(entry.get("content") or {}, shop)
                    if offer and (not offer["end"] or offer["end"] >= day):
                        offers[offer["id"]] = offer
        counts[shop] = sum(o["shop"] == shop for o in offers.values())
    print(day, counts)
    if sum(1 for n in counts.values() if n) < 3:
        sys.exit("Too few shops returned offers; keeping the last published page.")
    out = pathlib.Path(__file__).parent / "site" / "offers.json"
    out.write_text(json.dumps({
        "updated": today.isoformat(),
        "shops": [shop for shop, _ in SHOPS],
        "offers": list(offers.values()),
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main()
