"""Relevés KRC (PrestaShop) et Raptor Nutrition (Shopify)."""
from html import unescape
import json
import re
import time
from urllib.request import Request, urlopen

import hsn_tracker as core


def config(slug, brand, domain):
    return core.SiteConfig(brand, brand, domain, slug, core.ROOT_DIR / f"{slug}_errors.log",
                           f"{slug}-dashboard.html", f"{slug}.html")


KRC = config("krc", "KRC Nutrition", "www.krc-nutrition.com")
RAPTOR = config("raptor", "Raptor Nutrition", "raptornutrition.fr")
SITES = [KRC, RAPTOR]
# https://www.krc-nutrition.com/content/4-a-propos-
# https://raptornutrition.fr/pages/engagements-qualite
BLURBS = {
    KRC.brand: "KRC mise sur la vente directe et la fabrication ou le conditionnement en Alsace "
               "pour proposer des tarifs compétitifs. Les commandes rouvrent à midi, heure de Paris, et ferment dès que la capacité du jour est atteinte. Les formats disponibles restent classés avec la mention « Vente limitée ».",
    RAPTOR.brand: "Raptor revendique une fabrication française et du lait 100 % français pour "
                  "sa whey. Les teneurs sont relevées par parfum sur la fiche du produit.",
}
RAPTOR_URL = "https://raptornutrition.fr/products/whey-isolate-lait-francais"
KRC_ROOT = "https://www.krc-nutrition.com/accueil/"
# Valeurs pour 100 g de poudre vendue, vérifiées sur les étiquettes PDF du 28/12/2026.
# Exiger la même variante et la même étiquette pour éviter de reporter la teneur
# d'une autre saveur ou d'utiliser le taux de la matière première (WPI90, WPC80).
KRC_LABELS = {
    "198-421-proteine-iso-digest-neutre-france-2-kg.html":
        ("Isolat de whey native ISO Digest+ · Neutre", "ISO-Digest+-390X140-FR-Neutre.pdf", 84.9),
    "152-353-proteine-signature-wpi90-france-2-kg.html":
        ("Isolat de whey native Signature WPI90 · Chocolat",
         "KRC-SIGNATURE-450X150-ISO-CHOCO-valeurs-corrigees-v3.pdf", 80.6),
    "71-354-proteine-signature-whey80-france-2-kg.html":
        ("Whey concentrée Signature Whey80 · Chocolat", "KRC-SIGNATURE-450X150-WHEY-CHOCO-2026.pdf", 72.8),
    "222-470-creatine-neutre-monohydrate-1-kg-333-jours.html":
        ("Créatine monohydrate Creapure® · Neutre", "KRC-CREAPURE_1K-300x103-2026.pdf", None),
}


def row(name, size, price, url, stock, protein):
    price = float(price)
    if not 0 < price < 10000 or (protein is not None and not 0 < protein <= 100):
        raise ValueError("Prix ou composition invalide")
    product = dict(name=name, size=size, price=price, url=url, en_stock=stock,
                   px_kg=round(price / core._parse_size_kg(size), 2))
    nutrition = {"proteines_100g": protein} if protein else {}
    return core._enrich_row(product, {"nutrition": nutrition}, "whey" if protein else "creatine")


def parse_krc(source, slug):
    name, label, protein = KRC_LABELS[slug]
    data = re.search(r'id="product-details"\s+data-product="([^"]+)"', source)
    if not data or not re.search(r'"priceCurrency"\s*:\s*"EUR"', source):
        raise ValueError("Fiche KRC en euros introuvable")
    item = json.loads(unescape(data[1]))
    if (f"{item['id_product']}-{item['id_product_attribute']}" != "-".join(slug.split("-", 2)[:2])
            or "/img/cms/" + label not in source):
        raise ValueError("Référence ou étiquette KRC modifiée")
    weight = re.search(r'\b(\d+)\s*KG\b', item["name"], re.I)
    if not weight:
        raise ValueError("Poids KRC absent")
    # Même avec « available », le mode catalogue interdit de commander.
    available = item["availability"] == "available" and str(item["available_for_order"]) == "1"
    mode = re.search(r'"is_catalog"\s*:\s*(true|false)', source)
    if not mode:
        raise ValueError("Mode de commande KRC inconnu")
    closed = mode[1] == "true" or bool(re.search(r'ukooOrderLimitCatalogModeAtLoad\s*=\s*true', source))
    result = row(name, weight[1] + "kg", item["price_amount"], KRC_ROOT + slug, available and not closed, protein)
    result["vente_limitee"] = available
    return [result]


def parse_raptor(source):
    text = re.sub(r'<(script|style)\b.*?</\1>', ' ', source, flags=re.I | re.S)
    text = " ".join(unescape(re.sub(r'<[^>]+>', ' ', text)).split())
    size = re.search(r'portions par pot de (\d+) g\b', text)
    if not size:
        raise ValueError("Poids Raptor absent")
    for block in re.findall(r'<script[^>]*ld\+json[^>]*>(.*?)</script>', source, re.I | re.S):
        doc = json.loads(block)
        for product in doc.get("@graph", []) if isinstance(doc, dict) else []:
            if product.get("@type") != "Product" or product.get("url") != RAPTOR_URL:
                continue
            rows = []
            for offer in product["offers"]:
                flavour = offer["name"]
                stock = offer["availability"].split("/")[-1]
                if (offer["priceCurrency"] != "EUR" or stock not in ("InStock", "OutOfStock")
                        or not re.fullmatch(re.escape(RAPTOR_URL) + r'\?variant=\d+', offer["url"])):
                    raise ValueError("Offre Raptor non reconnue")
                table = re.search(re.escape(flavour) + r' Valeurs nutritionnelles[^.]{0,80}?Pour 100 g de poudre '
                                  r'Pour 30 g de poudre (.{0,400}?)Protéines ([\d.,]+) g\b', text)
                if not table or "Aminogramme" in table[1] or "Valeurs nutritionnelles" in table[1]:
                    raise ValueError(f"Teneur Raptor absente pour {flavour}")
                rows.append(row("Whey! Isolate · " + flavour, size[1] + "g", offer["price"],
                                offer["url"], stock == "InStock", float(table[2].replace(",", "."))))
            return rows
    raise ValueError("Produit Raptor introuvable")


def main():
    failed = False
    for cfg in SITES:
        try:
            rows = []
            for slug in KRC_LABELS if cfg == KRC else [""]:
                url = KRC_ROOT + slug if cfg == KRC else RAPTOR_URL
                if rows:
                    time.sleep(1)
                with urlopen(Request(url, headers={"User-Agent": "VraiPrix/1.0"}), timeout=25) as response:
                    source = response.read().decode("utf-8")
                rows.extend(parse_krc(source, slug) if cfg == KRC else parse_raptor(source))
            clean, ok, reason = core.sanity_check_rows(rows, cfg)
            if not ok:
                raise ValueError(reason)
            core.append_rows(clean, cfg)
            print(cfg.brand, len(clean), "formats relevés")
        except (OSError, KeyError, ValueError, TypeError) as error:
            print(url, error)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
