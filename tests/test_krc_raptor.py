"""Contrôle du mode catalogue et des teneurs par parfum."""
import json
from html import escape

import pytest

import krc_raptor as kr


def test_krc_catalogue_and_pdf_revision():
    slug = next(iter(kr.KRC_LABELS))
    _, label, protein = kr.KRC_LABELS[slug]
    pid, attr, _ = slug.split("-", 2)
    item = dict(id_product=pid, id_product_attribute=attr, name="Isolat 2 KG", price_amount=76.9,
                availability="available", available_for_order="1")
    source = (f'<div id="product-details" data-product="{escape(json.dumps(item))}"></div>'
              f'<a href="/img/cms/{label}"></a>' + '"priceCurrency":"EUR","is_catalog":false')
    row, = kr.parse_krc(source, slug)
    assert row["en_stock"] and row["proteines_100g"] == protein
    assert row["px_kg"] == 38.45
    closed = kr.parse_krc(source.replace("false", "true"), slug)[0]
    assert not closed["en_stock"] and closed["vente_limitee"]
    sold_out = kr.parse_krc(source.replace('available&quot;', 'unavailable&quot;'), slug)[0]
    assert not sold_out["vente_limitee"] and not sold_out["en_stock"]
    assert not kr.parse_krc(source + "ukooOrderLimitCatalogModeAtLoad = true", slug)[0]["en_stock"]
    with pytest.raises(ValueError):
        kr.parse_krc(source.replace(label, "reformulation.pdf"), slug)


def test_raptor_flavour_and_stock():
    offers = [dict(name=name, price=49.99, priceCurrency="EUR", availability=stock,
                   url=f"{kr.RAPTOR_URL}?variant={index}")
              for index, (name, stock) in enumerate([("Vanille", "InStock"), ("Chocolat", "OutOfStock")])]
    page = {"@graph": [{"@type": "Product", "url": kr.RAPTOR_URL, "offers": offers}]}
    source = f'<script type="application/ld+json">{json.dumps(page)}</script>25 portions par pot de 750 g '
    for name, value in [("Chocolat", "82,5"), ("Vanille", "83")]:
        source += f"{name} Valeurs nutritionnelles Pour 100 g de poudre Pour 30 g de poudre Protéines {value} g 25 g "
    vanilla, chocolate = kr.parse_raptor(source)
    assert vanilla["size"] == "750g" and vanilla["proteines_100g"] == 83 and vanilla["en_stock"]
    assert chocolate["proteines_100g"] == 82.5 and not chocolate["en_stock"]
    with pytest.raises(ValueError):
        kr.parse_raptor(source.replace("Protéines 82,5 g", ""))


def test_limited_ranked_without_claiming_stock(tmp_path, monkeypatch):
    core = kr.core
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    monkeypatch.setattr(core, "DOCS_DIR", tmp_path)
    rows = [dict(kr.row("Whey", "1kg", 24, "https://www.krc-nutrition.com/accueil/a", False, 80),
                 vente_limitee=True),
            dict(kr.row("Rupture", "1kg", 15, "https://www.krc-nutrition.com/accueil/b", False, 80),
                 vente_limitee=False)]
    for _ in range(2):
        core.append_rows(rows, kr.KRC)
    snap = core._site_snapshot(kr.KRC)
    assert [it["produit"] for it in snap["items"]] == ["Whey"]
    assert len(core.load_rows(kr.KRC)) == 2
    data = json.loads(core.generate_api([kr.KRC]).read_text(encoding="utf-8"))
    sizes = {p["name"]: p["sizes"][0] for p in data["products"]}
    assert sizes["Whey"]["rank"] == 1 and sizes["Whey"]["limited"]
    assert not sizes["Whey"]["inStock"]
    assert sizes["Rupture"]["rank"] is None


def test_raptor_native_all_flavours(tmp_path, monkeypatch):
    core = kr.core
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    monkeypatch.setattr(core, "DOCS_DIR", tmp_path)
    rows = [kr.row(f"Whey! Isolate · {flavour}", "750g", 49.99,
                   f"{kr.RAPTOR_URL}?variant={i}", i == 0, 83)
            for i, flavour in enumerate(["Vanille", "Chocolat", "Caramel beurre salé"])]
    core.append_rows(rows, kr.RAPTOR)
    products = json.loads(core.generate_api([kr.RAPTOR]).read_text(encoding="utf-8"))["products"]
    assert len(products) == 3
    for p in products:
        assert p["family"] == "whey:superieure"
        assert "native" in p["tags"] and "isolat_cfm" not in p["tags"]
    vanilla, = core._site_snapshot(kr.RAPTOR)["items"]
    assert vanilla["produit"] == "Whey! Isolate · Vanille" and vanilla["prot"] == 83
    assert core._whey_tier(core._product_whey_types("", vanilla["produit"],
                                                    kr.RAPTOR_URL + "-autre")) == "basique"
