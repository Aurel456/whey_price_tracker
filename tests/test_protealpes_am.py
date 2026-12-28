"""Contrôles des formats, de la devise et du lien variante / teneur."""
import json
from html import escape

import pytest

import protealpes_am as pa


def page(cfg, slug, **values):
    return '<script type="application/ld+json">' + json.dumps(
        dict(name="Test", url=pa.page_url(cfg, slug), **values)) + '</script>'


def test_creatine_independent_stocks_and_prices():
    url = pa.page_url(pa.PA, "creatine")
    data = [dict(attributes={"attribute_pa_poids": weight}, display_price=price,
                 is_in_stock=stock, is_purchasable=True, variation_is_active=True)
            for weight, price, stock in [("250-g", 25, True), ("1-kg", 57, False)]]
    source = page(pa.PA, "creatine", offers=[{"priceCurrency": "EUR", "lowPrice": 25}])
    source += f'<form action="{url}" data-product_variations="{escape(json.dumps(data))}">'
    first, second = pa.parse(source, pa.PA, "creatine")
    assert first["cout_kg_creatine"] == 100
    assert second["size"] == "1000g" and second["price"] == 57
    assert second["en_stock"] is False


def test_whey_per_100():
    source = page(pa.PA, "vanille", sku="WHEYSSA750VAN", offers=[
        dict(priceSpecification=[dict(priceCurrency="EUR", price="39.95")],
             availability="https://schema.org/InStock")])
    source += """750 g – 25 portions Pour 100 g Par portion de 30 g
    Protéines (Nx6,25 sur matière humide) – Règlement (UE) 1169/2011 74,0 g 22,2 g"""
    row, = pa.parse(source, pa.PA, "vanille")
    assert row["proteines_100g"] == 74
    with pytest.raises(ValueError):
        pa.parse(source.replace("EUR", "USD"), pa.PA, "vanille")


def test_am_composition_matches_variant():
    url = pa.page_url(pa.AM, "whey-isolate")
    offer = dict(priceCurrency="EUR", availability="InStock", url=url+"?variant=42", price=42)
    source = page(pa.AM, "whey-isolate", hasVariant=[
        dict(name="PURE - Vanille - Sachet de 700 g", offers=offer),
        dict(name="PURE - Vanille - 3 sachets de 700 g", offers=offer)])
    source += """<div id="composition-variant-43">Informations nutritionnelles Pour 100 g de poudre
    Glucides 5 g Protéines 74 g</div><div id="composition-variant-42">
    Informations nutritionnelles Pour 100 g de poudre Glucides 3 g Protéines 86 g</div>"""
    row, = pa.parse(source, pa.AM, "whey-isolate")
    assert row["proteines_100g"] == 86 and row["size"] == "700g"
    with pytest.raises(ValueError):
        pa.parse(source.replace("Protéines 86 g", ""), pa.AM, "whey-isolate")
