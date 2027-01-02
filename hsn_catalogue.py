"""Relevé des fiches HSN connues, sans navigation ni exécution des scripts marchands."""
from html import unescape
import re
from time import sleep
from urllib.error import HTTPError

import hsn_tracker as core
import public_prices


def tables(source):
    for table in re.findall(r"<table\b[^>]*>(.*?)</table>", source, re.S):
        rows = []
        for line in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table, re.S):
            cells = re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", line, re.S)
            rows.append([" ".join(unescape(re.sub("<[^>]+>", " ", cell)).split()) for cell in cells])
        if not rows or not rows[0]:
            continue
        if rows[0][0] == "Quantité de nutriments":
            yield {"heading": "Valeurs nutritionnelles", "rows": rows}
        elif rows[0][0] == "Acide aminé":
            yield {"heading": "Acides aminés", "rows": rows}


def parse(source, url):
    # Des produits associés peuvent précéder le formulaire principal.
    pid = re.search(r'id="product-price-(\d+)"', source)[1]
    marker = re.search(r"""initConfigurableOptions\(\s*['"]""" + pid + r"""['"]\s*,""", source)
    config = core.extract_spconfig(source[marker.start():])
    variants = core.configured_weights(config, pid, details=True)
    name = unescape(re.sub("<[^>]+>", "", re.search(r"<h1\b[^>]*>(.*?)</h1>", source, re.S)[1])).strip()
    values = list(tables(source))
    nutrition = core._parse_nutrition(values)
    kind = core._detect_product_type(url)
    nutrient = {"whey": "proteines_100g", "omega3": "epa_mg_dose", "creatine": "creatine_g_dose"}[kind]
    if not name or not variants or not nutrition.get(nutrient):
        raise ValueError("Fiche HSN incomplète")
    info = {"nutrition": nutrition, "amino_acids": core._parse_amino_acids(values)}
    return [core._enrich_row(dict(v, name=name, url=url), info, kind) for v in variants]


def catalogue():
    history = core._read_csv(core.HSN_CFG.prices_path)
    latest = max(r["Date"] for r in history)
    return list(dict.fromkeys(r["URL"] for r in history if r["Date"] == latest))


def collect(pages):
    rows = []
    for index, url in enumerate(pages):
        if not re.fullmatch(r"https://www\.hsnstore\.fr/marques/[a-z0-9-]+/[a-z0-9-]+", url):
            raise ValueError("URL HSN inattendue")
        if index:
            sleep(2)
        target = url.replace("1000mg", "1000-mg") if url == core.HSN_FISH_OIL else url
        result = public_prices.fetch(target, True)
        source = result.source if isinstance(result, public_prices.Page) else result
        rows.extend(parse(source, url))
    return rows


def save(rows, pages):
    clean, ok, reason = core.sanity_check_rows(rows)
    keys = {(r["url"], r["size"]) for r in clean}
    if not ok or len(keys) != len(rows) or {u for u, _ in keys} != set(pages):
        raise ValueError(f"Couverture HSN incomplète · {reason}")
    if any(type(r["en_stock"]) is not bool or not 0 < float(r["price"]) < 10000 for r in clean):
        raise ValueError("Prix ou disponibilité HSN invalide")
    core.append_rows(clean)
    print(f"HSN · {len(pages)} fiches, {len(clean)} formats, {sum(r['en_stock'] for r in clean)} en stock")


if __name__ == "__main__":
    try:
        pages = catalogue()
        save(collect(pages), pages)
    except HTTPError as error:
        print(f"HSN · HTTP {error.code}, arrêt sans écriture")
        raise SystemExit(3 if error.code in (403, 429) else 1)
    except Exception as error:
        print(f"HSN · échec du relevé ({type(error).__name__})")
        raise SystemExit(1)
