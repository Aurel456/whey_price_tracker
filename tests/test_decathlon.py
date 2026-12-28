"""Contrôles des formats, prix et tableaux Decathlon."""
import json

import pytest

import decathlon_tracker as d


def page(path, name, stock="InStock", currency="EUR"):
    group = "#ItemGroup-" + path.split("/")[1]
    nodes = [
        {"@type": "ProductGroup", "@id": group, "brand": {"name": "DECATHLON"}},
        {"@type": "Product", "isVariantOf": {"@id": group}, "name": name, "offers": {
            "url": d.BASE + path, "availability": "https://schema.org/" + stock,
            "priceSpecification": {"price": 36, "priceCurrency": currency, "valueAddedTaxIncluded": True}}},
    ]
    return '<script type="application/ld+json">' + json.dumps({"@graph": nodes}) + '</script>'


@pytest.mark.parametrize("table", [
    "Tableau nutritionnel : POUR 100 g | PAR PORTION DE 30 g\nProtéines: 80 g | 24 g",
    "Pour 100g / pour 30g : Protéines : 80 / 24",
])
def test_decathlon_whey(table):
    path = d.PAGES[0]
    row = d.parse(page(path, "Whey 900g", stock="OutOfStock") + f"<p>{table}</p>", path)
    assert row["en_stock"] is False
    assert row["px_kg_proteine"] == 50


def test_decathlon_creatine():
    path = d.PAGES[1]
    row = d.parse(page(path, "Créatine 300g"), path)
    assert row["en_stock"] is True
    assert row["cout_kg_creatine"] == 120
    for overrides in ({"stock": "PreOrder"}, {"currency": "USD"}, {"name": "Créatine 250g"}):
        with pytest.raises(ValueError):
            d.parse(page(path, **{"name": "Créatine 300g", **overrides}), path)


def test_decathlon_rejects_reversed_or_contradictory_tables():
    with pytest.raises(ValueError):
        d.protein("<p>30 g | 100 g Protéines : 24 | 80</p>")
    with pytest.raises(ValueError):
        d.protein("<p>100 g | 30 g Protéines : 80 | 24</p><p>100 g | 30 g Protéines : 90 | 27</p>")
