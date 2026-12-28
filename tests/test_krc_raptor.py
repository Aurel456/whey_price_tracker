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
    assert not kr.parse_krc(source.replace("false", "true"), slug)[0]["en_stock"]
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
