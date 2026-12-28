"""Relevés ciblés sur les fiches françaises publiques, sans navigateur."""
from datetime import date
import html
import json
import re
from urllib.request import Request, urlopen

import hsn_tracker as core


def config(name, domain):
    slug = name.lower()
    return core.SiteConfig(name, name, domain, slug, core.ROOT_DIR / "errors.log",
                           f"{slug}-dashboard.html", f"{slug}.html")


NM = config("Nutrimuscle", "www.nutrimuscle.com")
ESN = config("ESN", "fr.esn.com")
BULK = config("Bulk", "www.bulk.com")
PAGES = {
    NM: {"creatine-micronisee-opticreatine": "creatine", "whey-native": "whey",
         "whey-native-isolate": "whey"},
    ESN: {"esn-ultrapure-creatine-monohydrate": "creatine"},
    BULK: {"creatine-monohydrate-eu/bpb-cmon-0000-eu1": "creatine"},
}


def page_url(cfg, path):
    return "https://" + cfg.site_domain + ("/fr" if cfg == BULK else "") + "/products/" + path


def products(source):
    for block in re.findall(r'<script\b[^>]*ld\+json[^>]*>(.*?)</script>', source, re.I | re.S):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict):
                yield from item.get("@graph", [item])


def protein(source, flavour):
    # Le numéro des tableaux change selon les références et les arômes.
    key = re.search(r'<option value="(nut-' + re.escape(flavour.lower()) +
                    r'-\d+)">Pour\s*100\s*g</option>', source, re.I)
    if not key:
        return None
    table = re.search(r'data-table-id="' + key[1] + r'"[^>]*>(.*?)</table>', source, re.S)
    if not table:
        return None
    text = html.unescape(re.sub('<[^>]*>', ' ', table[1]))
    match = re.search(r'Protéines\s+(\d+(?:[,.]\d+)?)\s*g\b', text, re.I)
    if match:
        value = float(match[1].replace(",", "."))
        if 0 < value <= 100:
            return value


def variants(source, cfg):
    for product in products(source):
        if cfg == BULK and product.get("sku") == "BPB-CMON-0000-EU1":
            for offer in product["offers"]:
                # SKU nature uniquement, poids vérifiés sur le sélecteur français.
                size = re.fullmatch(r'BPB-CMON-0000-(0100|0250|0500|1000)-EU', offer["sku"])
                if size:
                    yield "Créatine monohydrate", "Nature", int(size[1]), offer
            return
        if cfg != BULK and product.get("@type") == "ProductGroup" and product.get("hasVariant"):
            for variant in product["hasVariant"]:
                match = re.fullmatch(r'(.+?)(?: - | / )([^/]+) / (\d+(?:[.,]\d+)?\s*k?g)',
                                     variant["name"], re.I)
                if match:
                    yield match[1], match[2], round(core._parse_size_kg(match[3]) * 1000), variant["offers"]
            return


def parse(source, cfg, path):
    kind = PAGES[cfg][path]
    rows = {}
    for name, flavour, grams, offer in variants(source, cfg):
        if kind == "creatine" and flavour not in ("Nature", "Neutral"):
            continue
        url = offer.get("url", "")
        stock = offer.get("availability", "").split("/")[-1]
        if (not url.startswith(page_url(cfg, path) + "?") or stock not in ("InStock", "OutOfStock")
                or offer.get("priceCurrency") != "EUR" or not grams
                or (offer.get("priceValidUntil") or "9999") < date.today().isoformat()):
            continue
        price = core._to_float(offer.get("price"))
        if not price or not 0 < price < 10000:
            continue
        nutrition = {}
        if kind == "whey":
            value = protein(source, flavour)
            if value is None:
                continue
            nutrition["proteines_100g"] = value
        label = name + " · " + ("Nature" if flavour == "Neutral" else flavour)
        row = dict(name=label, size=f"{grams}g", price=price, url=url,
                   px_kg=round(price * 1000 / grams, 2), en_stock=stock == "InStock")
        key = label, grams
        if key in rows and rows[key]["url"] != url:
            raise ValueError(f"Format ambigu {key}")
        rows[key] = core._enrich_row(row, {"nutrition": nutrition}, kind)
    return list(rows.values())


def main():
    failed = False
    for cfg, paths in PAGES.items():
        rows = []
        for path in paths:
            try:
                request = Request(page_url(cfg, path), headers={"User-Agent": "VraiPrix/1.0"})
                with urlopen(request, timeout=25) as response:
                    found = parse(response.read().decode("utf-8"), cfg, path)
                if not found:
                    raise ValueError("Aucune offre exploitable")
                print(path, len(found))
                rows.extend(found)
            except (OSError, ValueError, KeyError, TypeError) as error:
                print(path, error)
                failed = True
        clean, ok, reason = core.sanity_check_rows(rows, cfg)
        if ok:
            core.append_rows(clean, cfg)
        else:
            print(cfg.brand, reason)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
