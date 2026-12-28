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

# Products bought often. Fruit and vegetables must be the whole product name, so
# that "Trauben" does not match grape juice.
PRODUCE = set("""paprika spitzpaprika petersilie tomaten strauchtomaten rispentomaten cherrytomaten
    dattelcherrytomaten banane bananen möhren karotten knoblauch gurke gurken salatgurke salatgurken
    minigurken birne birnen trauben tafeltrauben spinat blattspinat babyspinat radieschen clementinen
    orangen kiwi plattpfirsiche mango avocado champignons zitronen suppengrün lauchzwiebeln romana
    romanasalatherzen salatherzen zwiebeln kirschen erdbeeren himbeeren fenchel minze""".split())
DESCRIBING = set("""bio deutsche deutsches frische frischer helle hell dunkle dunkel rote rot grüne
    grün gelbe gelb kernlos kernlose mini lose strauch rispen cherry dattel spitz kg gold rocha
    conference mix bunt süße""".split())
# Other products, by brand and name.
FAVOURITES = re.compile(
    r"frischmilch|frische (voll|weide|land)?milch|müllermilch|ayran|kefir|buttermilch|\bskyr\b|"
    r"\beier\b(?!.?(likör|nudeln|salat|spätzle))|tomatenmark|kichererbsen|kidney.?bohnen|"
    r"hähnchen.?(brust|mini|innen)|thunfisch.?steak|\bbaguettes?\b|baguette parisienne|"
    r"ciabatta|pita|wraps|blätterteig|cr[eè]me fra[iî]che|buko|philadelphia|"
    r"lay.?s (classic|gesalzen)|mozzarella|pizzateig|rinder.?hack|schokobrötchen|"
    r"bauern.?gurken|gewürzgurken|cornichons|"
    r"(zott|protein|griechisch\w*)\W.{0,15}jog(h)?urt", re.I)
# Words that show a match is a different product.
NOT_FAVOURITE = re.compile(r"plombir|quarkcreme|mortadella|bunte eier|\bpizza\b|salami|eiscreme|sticks|cheestrings|käsezopf", re.I)
# Soft drinks: these brands, only in bottles of 1 litre or more.
DRINKS = re.compile(r"7.?up|pepsi|coca.?cola|schwip", re.I)
# "1 l = 1.43" is a price per litre, not a bottle size.
BIG_BOTTLE = re.compile(r"(?<![,.\d])(1|1[,.]\d+|2)\s*-?\s*(l\b|liter)(?!\s*=)", re.I)
SMALL_PACK = re.compile(r"0[,.](2|25|33|5)\s*-?\s*(l\b|liter)|\bdosen?\b", re.I)


def is_favourite(name, brand, desc):
    words = re.findall(r"[a-zäöüß]+", name.lower())
    if any(w in PRODUCE for w in words) and all(w in PRODUCE | DESCRIBING for w in words):
        return True
    title = f"{brand} {name}"
    if NOT_FAVOURITE.search(title):
        return False
    if DRINKS.search(title):
        return bool(BIG_BOTTLE.search(desc)) and not SMALL_PACK.search(desc)
    return bool(FAVOURITES.search(title))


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


# The "Schoko & Veggie-Gummis" section: premium chocolate brands, and gummies that
# are labelled vegetarian or vegan (Katjes makes no gelatine sweets).
PREMIUM_CHOCOLATE = re.compile(
    r"ferrero|raffaello|\brocher\b|mon ch[ée]ri|giotto|k[üu]sschen|lindt|lindor|\bmerci\b|"
    r"toblerone|godiva|niederegger|guylian|leonidas", re.I)
NOT_CHOCOLATE = re.compile(r"nutella|brotaufstrich", re.I)
GUMMY = re.compile(r"gummi|gummib|lakritz|weingumm|katjes", re.I)
# Chocolate with alcohol is left out.
ALCOHOL = re.compile(
    r"mon ch[ée]ri|alkohol(?!frei)|likör|\brum|cognac|weinbrand|brandy|whisk|champagne|"
    r"sekt|marc de|kirschwasser|edelkirsch", re.I)
VEGGIE = re.compile(r"vegan|vegetar|veggie|katjes", re.I)


def treat_kind(title, text):
    """"schoko", "gummi" or "" for an offer's brand and name, and its full text."""
    if GUMMY.search(title) and VEGGIE.search(text) and not re.search(r"gelatine|schwein", text, re.I):
        return "gummi"
    if (PREMIUM_CHOCOLATE.search(title) and not NOT_CHOCOLATE.search(title)
            and not ALCOHOL.search(f"{title} {text}".replace("ohne Alkohol", ""))):
        return "schoko"
    return ""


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
            twins = [o for o in twins if o["price"] / o["qty"] < offer["price"] / offer["qty"] * 0.95]
        if twins:
            best = min(twins, key=lambda o: o["per"][0] if o["per"] else o["price"] / o["qty"])
            offer["vs"] = {"shop": best["shop"], "price": best["price"], "qty": best["qty"], "same": True}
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
    full_desc = desc = " ".join(d.get("paragraph", "") for d in first.get("description") or [])
    every_name = " ".join(f'{p.get("brandName") or ""} {p.get("name") or ""}' for p in products)
    treat = treat_kind(f"{brand} {name}", f"{every_name} {full_desc}")
    if treat != "gummi" and is_pork(f"{every_name} {desc}"):
        return None
    old = deals.get("RECOMMENDED_RETAIL_PRICE") or deals.get("REGULAR_PRICE")
    if app and sale and not old:
        old = sale
    old_price = old["min"] if old and old["min"] > best["min"] else None
    # What the price is for: "3 für", "je kg", online only.
    terms = " ".join(c.get("other") or "" for c in best.get("conditions") or [])
    multi = re.search(r"\b(\d+)\s*für\b", terms, re.I)
    qty = int(multi[1]) if multi else 1
    single = None
    if qty > 1:
        regular = [d["min"] for d in content.get("deals") or []
                   if d.get("type") in ("REGULAR_PRICE", "RECOMMENDED_RETAIL_PRICE") and d.get("min")]
        old_price = max(regular) if regular and max(regular) > best["min"] else None
        single = min(regular) if regular and min(regular) < best["min"] else None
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
        "from_price": best["max"] != best["min"] or terms.strip().lower() == "ab",
        "qty": qty,
        "single": single,
        "cond": "je kg" if "je kg" in terms.lower() else "nur online" if "nur online" in terms.lower() else "",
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
        "fav": is_favourite(name, brand, full_desc),
        "treat": treat,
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
                   for o in everything if o["shop"] in ours or o["treat"]}.values())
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
