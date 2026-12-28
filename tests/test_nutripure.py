"""Fiches minimales hors ligne, avec les unités des tables Nutripure."""
import json
from html import escape

import pytest

from nutripure_tracker import parse_product


def page(pid, size, table, availability="available"):
    details = {"id_product": pid, "name": "Test", "price_amount": 30,
               "availability": availability, "available_for_order": "1",
               "attributes": {"4" if pid == 2 else "1": {"name": size}}}
    return ('<meta property="product:price:currency" content="EUR">'
            f'<div id="product-details" data-product="{escape(json.dumps(details))}"></div>'
            f'<table>Informations nutritionnelles {table}</table>')


def test_protein_uses_wet_weight():
    row = parse_product(page(13, "Sachet 750G", "Pour 100g Protéines (Nx6.38) (matière sèche) 94g "
                             "Protéines (Nx6.25) (matière humide) 80,0g"), "whey")
    assert row["px_kg_proteine"] == 50
    assert row["size"] == "750g"


def test_omega_per_capsule():
    row = parse_product(page(2, "270 capsules (3 mois)", "Quantité par dose journalière (3 capsules) "
                             "Dont EPA 1260 mg Dont DHA 900 mg"), "omega3")
    assert (row["epa_mg_dose"], row["dha_mg_dose"]) == (420, 300)
    assert row["cout_g_epa_dha"] == round(30 / (270 * .72), 3)


def test_creatine_stock_and_unexpected_formats():
    row = parse_product(page(16, "150G", "", "unavailable"), "creatine")
    assert row["en_stock"] is False
    assert row["cout_kg_creatine"] == 200
    with pytest.raises(ValueError):
        parse_product(page(16, "2 x 150G", ""), "creatine")
    with pytest.raises(ValueError):
        parse_product(page(13, "Sachet 750G", ""), "whey")
