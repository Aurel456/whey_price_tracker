"""Relevé des formats par défaut de trois fiches publiques Nutripure."""
import json
import math
import re
import time
from html import unescape
from pathlib import Path
import subprocess

import hsn_tracker as core

NP_CFG = core.SiteConfig(
    name="Nutripure", brand="Nutripure", site_domain="nutripure.fr", slug="nutripure",
    error_log_path=Path("nutripure_errors.log"), dashboard_docs="nutripure-dashboard.html",
    reco_docs="nutripure.html",
)
PAGES = {
    "whey": "musculation/13-whey-isolate-native",
    "creatine": "musculation/16-creatine-monohydrate-creapure",
    "omega3": "sante/2-omega-3-EPAX",
}


def parse_product(source, kind):
    match = re.search(r'id="product-details"\s+data-product="([^"]+)"', source)
    if not match:
        raise ValueError("Fiche PrestaShop absente")
    product = json.loads(unescape(match[1]))
    path = PAGES[kind]
    if str(product["id_product"]) != path.split("/")[1].split("-")[0]:
        raise ValueError("Produit inattendu")
    price = float(product["price_amount"])
    if not math.isfinite(price) or price <= 0 or 'property="product:price:currency" content="EUR"' not in source:
        raise ValueError("Prix en euros introuvable")
    label = product["attributes"]["4" if kind == "omega3" else "1"]["name"]
    row = dict(name=product["name"], url=f"https://www.nutripure.fr/fr/{path}.html",
               price=price, en_stock=product["availability"] == "available"
               and str(product["available_for_order"]) == "1")
    tables = [" ".join(unescape(re.sub(r"<[^>]+>", " ", t)).split())
              for t in re.findall(r"<table\b.*?</table>", source, re.I | re.S)]
    text = next((t for t in tables if t.startswith("Informations nutritionnelles")), "")

    def number(pattern, value=text):
        m = re.search(pattern, value, re.I)
        if not m:
            raise ValueError(f"Format ou composition non reconnu : {pattern}")
        n = float(m[1].replace(",", "."))
        if n <= 0:
            raise ValueError("Quantité nulle")
        return n

    nutrition = {}
    if kind == "omega3":
        caps = number(r"(\d+) capsules", label)
        row["size"] = f"{caps:g} capsules"
        dose = number(r"dose journalière \((\d+) capsules\)")
        for key in ("epa", "dha"):
            nutrition[key + "_mg_dose"] = number(rf"Dont {key} (\d+) mg") / dose
    else:
        size = re.fullmatch(r"(?:Sachet )?(\d+(?:[.,]\d+)?)\s*(kg|g)", label, re.I)
        if not size:
            raise ValueError(f"Poids non reconnu : {label}")
        row["size"] = size[1] + size[2].lower()
        row["px_kg"] = round(price / core._parse_size_kg(row["size"]), 2)
        if kind == "whey":
            # Matière humide = poudre vendue, facteur azote standard 6,25.
            protein = number(r"Pour 100\s*g .*?Protéines \(Nx6[.,]25\) \(matière humide\) ([\d.,]+)\s*g")
            if protein > 100:
                raise ValueError("Teneur en protéines invalide")
            nutrition["proteines_100g"] = protein
    return core._enrich_row(row, {"nutrition": nutrition}, kind)


def main():
    rows = []
    for kind, path in PAGES.items():
        if rows:
            time.sleep(1)
        url = f"https://www.nutripure.fr/fr/{path}.html"
        result = subprocess.run(
            ["curl", "--silent", "--show-error", "--max-time", "30",
             "--write-out", "\n%{http_code}", url], check=True, stdout=subprocess.PIPE)
        body, _, status = result.stdout.rpartition(b"\n")
        if status == b"403":
            print(f"Nutripure refuse l’accès à {url} (HTTP 403). Aucun prix ajouté.")
            return 3
        if status != b"200":
            raise RuntimeError(f"Nutripure HTTP {status.decode()} sur {url}")
        row = parse_product(body.decode("utf-8"), kind)
        print(row["name"], row["size"], row["price"], "EUR")
        rows.append(row)
    # Écrire les trois fiches ensemble pour éviter un relevé partiel.
    core.append_rows(rows, NP_CFG)


if __name__ == "__main__":
    raise SystemExit(main())
