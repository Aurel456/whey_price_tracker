"""Offres de la marque Decathlon sur les fiches publiques françaises."""
from html import unescape
import re
import subprocess
import time

import hsn_tracker as core
from merchants_tracker import config, products

DECATHLON = config("Decathlon", "www.decathlon.fr")
SITES = [DECATHLON]
BLURBS = {"Decathlon": "Sélection de la marque Decathlon en France. Whey par parfum et format, isolat et créatine monohydrate Creapure® en poudre."}
BASE = "https://www.decathlon.fr/p/"
PAGES = (
    "pure-whey-proteine-100percent-isolate-gout-neutre-900g/361888/g78m8941118",
    "creatine-monohydrate-creapure-gout-neutre-300g/327680/g78m8601333",
    "whey-proteine-chocolat-900g/336418/g122m8667959",
    "whey-proteine-vanille-900g/336442/g116m8667969",
    "pure-whey-proteine-100percent-isolate-chocolat-900g/339686/g122m8756408",
    "pure-whey-proteine-100percent-isolate-chocolat-2kg/339578/g122m8756409",
    "pure-whey-proteine-100percent-isolate-vanille-900g/339761/g116m8756411",
)


def protein(source):
    # La première colonne doit explicitement correspondre à 100 g.
    values = set()
    for block in re.findall(r"<p\b[^>]*>([^<]*)</p>", source, re.I):
        text = " ".join(unescape(block).split())
        if not re.match(r"(?:Tableau nutritionnel\s*:\s*)?(?:Pour )?100\s*g\s*[|/]", text, re.I):
            continue
        match = re.search(r"Protéines\s*:\s*([\d.,]+)\s*g?\s*[|/]", text, re.I)
        if match:
            values.add(float(match[1].replace(",", ".")))
    if len(values) != 1 or not 0 < min(values) <= 100:
        raise ValueError("Teneur pour 100 g absente ou ambiguë")
    return values.pop()


def parse(source, path):
    url = BASE + path
    group = "#ItemGroup-" + path.split("/")[1]
    nodes = list(products(source))
    if not any(n.get("@id") == group and n.get("@type") == "ProductGroup"
               and n.get("brand", {}).get("name") == "DECATHLON" for n in nodes):
        raise ValueError("Gamme ou marque inattendue")
    product, = [n for n in nodes if n.get("@type") == "Product"
                and n.get("isVariantOf", {}).get("@id") == group and n["offers"]["url"] == url]
    offer = product["offers"]
    spec = offer["priceSpecification"]
    stock = offer["availability"].split("/")[-1]
    price = float(spec["price"])
    if (spec["priceCurrency"] != "EUR" or spec["valueAddedTaxIncluded"] is not True
            or not 0 < price < 10000 or stock not in ("InStock", "OutOfStock")):
        raise ValueError("Prix TTC en euros ou disponibilité non vérifiés")
    name, size = product["name"].rsplit(" ", 1)
    if not re.fullmatch(r"\d+k?g", size) or not path.split("/")[0].endswith("-" + size):
        raise ValueError("Format non confirmé")
    row = dict(name=name, size=size, price=price, url=url, en_stock=stock == "InStock",
               px_kg=round(price / core._parse_size_kg(size), 2))
    if path.startswith("creatine-"):
        return core._enrich_row(row, {}, "creatine")
    ingredients = re.search(r"<p\b[^>]*>\s*INGR[EÉ]DIENTS?\s*:\s*([^<]+)</p>", source, re.I)
    return core._enrich_row(row, {
        "ingredients": unescape(ingredients[1]).strip() if ingredients else "",
        "nutrition": {"proteines_100g": protein(source)},
    }, "whey")


def main():
    rows = []
    for i, path in enumerate(PAGES):
        if i:
            time.sleep(1)
        try:
            source = subprocess.check_output(
                ["curl", "-fsSL", "--max-time", "25", BASE + path], encoding="utf-8")
            row = parse(source, path)
            print(row["name"], row["size"], row["price"], "EUR")
            rows.append(row)
        except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
            print(path, error)
            if isinstance(error, subprocess.CalledProcessError) and error.returncode == 22:
                break
    clean, ok, reason = core.sanity_check_rows(rows, DECATHLON)
    if not ok:
        print(reason)
        return 1
    core.append_rows(clean, DECATHLON)
    return int(len(clean) != len(PAGES))


if __name__ == "__main__":
    raise SystemExit(main())
