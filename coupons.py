"""Build site/coupons.json from the output of coupons_extract.js: python coupons.py raw.txt"""
import datetime as dt
import json
import pathlib
import re
import sys

# Better product matching for coupons whose title differs from the offer name.
KNOWN = {
    "Bauernbaguette": r"^(bauern)?(baguette|ciabatta)$", "Snack Day Chips": r"snack ?day.*(chips.*paprika|flips)",
    "Burg Schöneck": r"burg sch(ö|oe)neck", "Geschnetzeltes": r"hähnchen.?geschnetzeltes", "Zitronen": r"\bzitronen$",
    "Cornflakes": r"crownfield.*corn.?flakes", "Fettarmer Kefir": r"milbona.*fettarm.*kefir",
    "Eier": r"eier.*bodenhaltung", "Tomatenmark": r"baresa.*tomatenmark", "Lachsforelle": r"nautica.*lachsforelle",
}


def pattern(title):
    for key, value in KNOWN.items():
        if key in title:
            return value
    words = [w for w in re.findall(r"[a-zäöüß]{4,}", title.lower()) if w not in ("oder", "frische", "frisches")]
    return "".join(f"(?=.*{w})" for w in words) if words else None


def parse(row, today):
    img, *fields = row.split("|")
    lines = [l for l in fields if not l.startswith(("Max.", "Aktivier"))]
    start = next(i for i, l in enumerate(lines) if re.match(r"(-\s?\d|gratis)", l, re.I))
    end = next(i for i, l in enumerate(lines) if i > start and re.search(r"gültig|Endet|heute", l))
    raw, rest = lines[start], [l for l in lines[start + 1:end] if l != "sparen"]
    value = "gratis" if raw.lower() == "gratis" else re.sub(r"-\s?(\d+)\s?([%€])", r"-\1 \2", raw.rstrip("*"))
    note = next((l for l in rest if re.match(r"ab \d", l, re.I)), "")
    title = " ".join(l for l in rest if l != note).rstrip("* ")
    if note:
        note = "ab " + re.sub(r"(\d)€", r"\1 €", note[3:].rstrip("*")).replace("Einkaufswert", "Einkauf")
    if not title or title.startswith("Rabatt auf deinen"):
        title = "auf den ganzen Einkauf"
    days = re.search(r"\d+", lines[end])
    left = int(days[0]) if days else 1 if "morgen" in lines[end] else 0
    coupon = {"shop": "Lidl", "value": value, "title": title, "note": note,
              "end": (today + dt.timedelta(days=left)).isoformat(), "img": img}
    if title != "auf den ganzen Einkauf" and pattern(title):
        coupon["match"] = pattern(title)
    return coupon


def main():
    rows = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
    coupons = [parse(r, dt.date.today()) for r in rows if r.startswith("https://static-coupons.")]
    if not coupons:
        sys.exit("No in-store coupons found (signed out?). Nothing changed.")
    coupons.sort(key=lambda c: c["value"] != "gratis")
    out = pathlib.Path(__file__).parent / "site" / "coupons.json"
    others = [c for c in json.loads(out.read_text(encoding="utf-8")) if c["shop"] != "Lidl"]
    out.write_text(json.dumps(coupons + others, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(coupons), "Lidl coupons,", sum(c["value"] == "gratis" for c in coupons), "free")


if __name__ == "__main__":
    main()
