import json
from urllib.error import HTTPError

import pytest

import hsn_catalogue as h


def test_main_product_matching_stock_and_nutrition():
    config = {"productId": "21", "attributes": {"1": {"code": "content_weight", "options": [
        {"id": "5", "label": "500g", "products": ["2"]}]}},
        "index": {"2": {"1": "5"}}, "salable": [], "notSalable": {"1": {"5": ["2"]}},
        "optionPrices": {"2": {"finalPrice": {"amount": 16.20}}}, "stockQty": {"2": 0}}
    source = f"""<h1>Créatine</h1><span id="product-price-21"></span>
        initConfigurableOptions('11',{{}})
        initConfigurableOptions('21',{json.dumps(config)})
        <table><tr><th>Quantité de nutriments</th><th>Par dose</th></tr>
        <tr><td>Créatine</td><td>3000 mg</td></tr></table>"""
    row, = h.parse(source, "https://www.hsnstore.fr/marques/raw-series/creatine")
    assert row["en_stock"] is False
    assert row["cout_kg_creatine"] == 32.4
    assert row["creatine_g_dose"] == 3


def test_decline_stops_collection(monkeypatch):
    calls = []

    def refuse(url, use_curl):
        calls.append(url)
        raise HTTPError(url, 403, "refus", {}, None)

    monkeypatch.setattr(h.public_prices, "fetch", refuse)
    with pytest.raises(HTTPError):
        h.collect([h.core.HSN_FISH_OIL, h.core.CREATINE_URLS[0]])
    assert calls == [h.core.HSN_FISH_OIL.replace("1000mg", "1000-mg")]


def test_no_partial_snapshot(monkeypatch):
    monkeypatch.setattr(h.core, "sanity_check_rows", lambda rows: (rows, True, "ok"))
    row = dict(url="a", size="500g", price=10, en_stock=True)
    with pytest.raises(ValueError):
        h.save([row], ["a", "b"])
    with pytest.raises(ValueError):
        h.save([row, row], ["a"])
