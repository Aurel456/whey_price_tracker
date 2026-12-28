"""Fiches françaises Protéalpes et AM Nutrition, hors lots et abonnements."""
import json
import re
from datetime import date
from html import unescape
from time import sleep
from urllib.request import Request, urlopen

import hsn_tracker as core
from merchants_tracker import products


def config(slug, brand, domain):
    return core.SiteConfig(brand, brand, domain, slug, core.ROOT_DIR / f"{slug}_errors.log",
                           f"{slug}-dashboard.html", f"{slug}.html")


PA = config("protealpes", "Protéalpes", "protealpes.com")
AM = config("amnutrition", "AM Nutrition", "www.amnutrition.fr")
SITES = [PA, AM]
BLURBS = {
    PA.brand: "Whey vanille et cacao, avec ou sans sucres ajoutés, et créatine Creapure®. "
              "Les formules sous 70 g de protéines pour 100 g restent dans le tableau de bord.",
    AM.brand: "Gamme PURE. Les teneurs proviennent du tableau en ligne de chaque parfum. "
              "Sachets individuels de whey et de créatine, hors lots.",
}
PAGES = {
    PA: {"vanille-sans-sucres-ajoutes": "whey", "cacao-sans-sucres-ajoutes": "whey",
         "vanille": "whey", "cacao": "whey", "creatine": "creatine"},
    AM: {"whey-isolate": "whey", "pure-whey-proteine": "whey",
         "creatine-en-poudre": "creatine", "pure-creatine-creapure": "creatine"},
}


def page_url(cfg, slug):
    path = f"/produit/{slug}/" if cfg == PA else f"/products/{slug}"
    return "https://" + cfg.site_domain + path


def plain(source):
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", source)).split())


def offer_stock(offer):
    return {"InStock": True, "OutOfStock": False}[offer["availability"].rsplit("/", 1)[-1]]


def row(name, url, grams, price, stock, kind, protein=None, ingredients=""):
    price = float(price)
    if not (0 < grams <= 10000 and 0 < price < 10000 and type(stock) is bool):
        raise ValueError("Format, prix ou disponibilité invalide")
    nutrition = {}
    if kind == "whey":
        value = float(protein.replace(",", "."))
        if not 0 < value <= 100:
            raise ValueError("Teneur en protéines invalide")
        nutrition["proteines_100g"] = value
    offer = dict(name=name, url=url, size=f"{grams}g", en_stock=stock,
                 price=price, px_kg=round(price * 1000 / grams, 2))
    return core._enrich_row(offer, dict(nutrition=nutrition, ingredients=ingredients), kind)


def protealpes(source, product, kind):
    url, name = product["url"], product["name"]
    offer, = product["offers"]
    if offer.get("priceValidUntil", "9999") < date.today().isoformat():
        raise ValueError("Prix expiré")
    if kind == "creatine":
        # Ne jamais affecter le minimum de la fourchette WooCommerce à chaque pot.
        form = re.search(r'<form\b[^>]*action="' + re.escape(url) +
                         r'"[^>]*data-product_variations="([^"]+)"', source)
        if not form or offer["priceCurrency"] != "EUR":
            raise ValueError("Variantes en euros absentes")
        for variant in json.loads(unescape(form[1])):
            weight = variant["attributes"]["attribute_pa_poids"]
            match = re.fullmatch(r"(\d+)-(kg|g)", weight)
            if match and variant["variation_is_active"] and variant["is_purchasable"]:
                grams = int(match[1]) * (1000 if match[2] == "kg" else 1)
                yield row(name, url, grams, variant["display_price"], variant["is_in_stock"], kind)
    else:
        price, = offer["priceSpecification"]
        text = plain(re.sub(r"<script\b.*?</script>", "", source, flags=re.S))
        size = re.search(r"(\d+)\s*g\s*–\s*\d+ portions", text)
        protein = re.search(r"Pour 100 g Par portion.{1,350}?Protéines \(Nx6,25 sur matière humide\)"
                            r" – Règlement \(UE\) 1169/2011 ([\d.,]+) g", text)
        if not (size and size[1] in product["sku"] and protein and price["priceCurrency"] == "EUR"):
            raise ValueError("Poids, tableau nutritionnel ou prix absent")
        ingredient = re.search(r"Isolat de protéines de lactosérum\* .{1,440}?(?= Sans édulcorants| Description très détaillée)", text)
        yield row(name, url, int(size[1]), price["price"], offer_stock(offer),
                  kind, protein[1], ingredient[0] if ingredient else "")


def amnutrition(source, product, kind):
    # Le numéro Shopify relie le parfum à son propre tableau de composition.
    parts = re.split(r'id="composition-variant-(\d+)"', source)
    tables = dict(zip(parts[1::2], parts[2::2]))
    for variant in product["hasVariant"]:
        size = re.fullmatch(r"(.+?)\s+- Sachet de (\d+) g", variant["name"])
        if not size:
            continue
        offer = variant["offers"]
        identifier = re.fullmatch(re.escape(product["url"]) + r"\?variant=(\d+)", offer["url"])
        if not identifier or offer["priceCurrency"] != "EUR":
            raise ValueError("Variante ou devise inattendue")
        protein, ingredients = None, ""
        if kind == "whey":
            table = plain(tables[identifier[1]].split('class="variant-composition"', 1)[0])
            match = re.search(r"Informations nutritionnelles Pour 100 g de poudre.{1,350}?"
                              r"Protéines ([\d.,]+) g\b", table)
            if not match:
                raise ValueError(f"Teneur absente pour {size[1]}")
            protein = match[1]
            ingredient = re.search(r"Ingrédients (.{1,550}?) (?:Des erreurs ont été|Composition )", table)
            ingredients = ingredient[1] if ingredient else ""
        yield row(size[1], offer["url"], int(size[2]), offer["price"], offer_stock(offer),
                  kind, protein, ingredients)


def parse(source, cfg, slug):
    url = page_url(cfg, slug)
    parser = protealpes if cfg == PA else amnutrition
    for product in products(source):
        if product.get("url") == url and ("offers" if cfg == PA else "hasVariant") in product:
            rows = list(parser(source, product, PAGES[cfg][slug]))
            if rows and len({(r["name"], r["size"]) for r in rows}) == len(rows):
                return rows
            break
    raise ValueError("Fiche absente ou variantes ambiguës")


def main():
    failed = False
    for cfg in SITES:
        rows = []
        for i, slug in enumerate(PAGES[cfg]):
            if i:
                sleep(1)
            url = page_url(cfg, slug)
            try:
                with urlopen(Request(url, headers={"User-Agent": "VraiPrix/1.0"}), timeout=25) as response:
                    found = parse(response.read().decode("utf-8"), cfg, slug)
                rows.extend(found)
                print(url, len(found), "formats")
            except (OSError, KeyError, TypeError, ValueError) as error:
                print(url, error)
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
