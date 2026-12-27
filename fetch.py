"""Collect this week's offers from the public kaufDA leaflets into site/offers.json."""
import datetime as dt
import json
import pathlib
import re
import statistics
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
# Leaflets that are only used to compare prices; their offers are not listed.
COMPARE_ONLY = [("Aldi Nord", "Aldi-Nord"), ("Penny", "Penny-Markt"), ("REWE", "REWE")]
CHEAP = 0.7  # "very cheap": price per kg/litre at most 70 % of the middle price of its kind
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


def per_unit(deals):
    """Lowest price per kg, litre or wash load among the offer's deals, as (price, unit)."""
    found = []
    for deal in deals:
        if deal.get("type") not in ("SALES_PRICE", "SPECIAL_PRICE"):
            continue
        match = re.search(r"(\d*)\s*(kg|g|ml|l|WA)\b\s*=\s*(\d+(?:[.,]\d+)?)",
                          deal.get("priceByBaseUnit") or "", re.I)
        if match:
            amount, unit, price = int(match[1] or 1), match[2].lower(), float(match[3].replace(",", "."))
            if unit in ("g", "ml"):
                price, unit = price * 1000 / amount, "kg" if unit == "g" else "l"
            elif amount > 1:
                price /= amount
            if price > 0:
                found.append((round(price, 2), unit))
    return min(found) if found else None


def kind(product):
    """The narrowest food or drink category, ignoring brand and season trees."""
    names = [c.get("name") for c in product.get("categoryPaths") or []]
    if len(names) > 3 and names[2] in ("Lebensmittel", "Getränke") and "marken" not in names[3].lower():
        return names[-1]
    return None


def compare(offers):
    """Mark very cheap offers and name a cheaper one of the same kind."""
    kinds, same = {}, {}
    # Branded products often have no category: take it from the end of a word in
    # the name ("Alpenfrischkäse" is a "Frischkäse").
    known = sorted({o["kind"] for o in offers if o["kind"] and len(o["kind"]) >= 4}, key=len, reverse=True)
    for offer in offers:
        if not offer["kind"] and offer["food"]:
            words = re.findall(r"\w+", offer["name"].lower())
            offer["kind"] = next((k for k in known if any(w.endswith(k.lower()) for w in words)), None)
        if offer["per"]:
            unit = offer["per"][1]
            if offer["kind"]:
                kinds.setdefault((offer["kind"], unit), []).append(offer)
        if offer["brand"]:
            same.setdefault(f'{offer["brand"]} {offer["name"]}'.lower(), []).append(offer)
    for offer in offers:
        offer["cheap"], offer["vs"] = 0, None
        unit = offer["per"][1] if offer["per"] else None
        group = kinds.get((offer["kind"], unit), [])
        if len(group) >= 4 and len({o["shop"] for o in group}) >= 2:
            middle = statistics.median(o["per"][0] for o in group)
            price = offer["per"][0]
            if price <= CHEAP * middle:
                offer["cheap"] = round(100 - 100 * price / middle)
        # The same product (brand and name) for less in another shop.
        twins = [o for o in same.get(f'{offer["brand"]} {offer["name"]}'.lower(), [])
                 if o["shop"] != offer["shop"]]
        if offer["per"]:
            twins = [o for o in twins if o["per"] and o["per"][1] == unit and o["per"][0] < offer["per"][0] * 0.95]
        else:
            twins = [o for o in twins if o["price"] < offer["price"] * 0.95]
        if twins:
            best = min(twins, key=lambda o: o["per"][0] if o["per"] else o["price"])
            offer["vs"] = {"shop": best["shop"], "price": best["price"], "same": True}
            offer["cheap"] = 0
        elif not offer["cheap"] and len(group) >= 4:
            best = min(group, key=lambda o: o["per"][0])
            if best["shop"] != offer["shop"] and best["per"][0] <= CHEAP * offer["per"][0]:
                offer["vs"] = {"shop": best["shop"], "per": best["per"][0], "unit": unit,
                               "name": f'{best["brand"]} {best["name"]}'.strip()}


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
        "per": per_unit(content.get("deals") or []),
        "kind": kind(first),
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
    for shop, slug in SHOPS + COMPARE_ONLY:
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
    everything = list(offers.values())
    compare(everything)
    ours = {shop for shop, _ in SHOPS}
    # One card per product when a leaflet shows the same offer twice.
    listed = list({(o["shop"], o["brand"], o["name"], o["price"]): o
                   for o in everything if o["shop"] in ours}.values())
    print("very cheap:", sum(bool(o["cheap"]) for o in listed))
    if sum(1 for shop, _ in SHOPS if counts[shop]) < 3:
        sys.exit("Too few shops returned offers; keeping the last published page.")
    out = pathlib.Path(__file__).parent / "site" / "offers.json"
    out.write_text(json.dumps({
        "updated": today.isoformat(),
        "shops": [shop for shop, _ in SHOPS],
        "offers": [{k: v for k, v in o.items() if k not in ("per", "kind")} for o in listed],
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main()
