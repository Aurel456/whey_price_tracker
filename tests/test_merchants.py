import json

import hsn_tracker as core
import merchants_tracker as m


def page(data):
    return '<script type="application/ld+json">' + json.dumps(data) + '</script>'


def offer(cfg, path, **changes):
    return {**dict(url=m.page_url(cfg, path) + "?variant=12", price="24.90",
                   priceCurrency="EUR", availability="https://schema.org/InStock"), **changes}


def test_nutrimuscle_flavour():
    path = "whey-native"
    source = page({"@type": "ProductGroup", "hasVariant": [
        dict(name="Whey Native - Vanille / 1.00 kg", offers=offer(m.NM, path)),
        dict(name="Whey Native - Chocolat / 1.00 kg", offers=offer(m.NM, path))
    ]})
    assert not m.parse(source, m.NM, path)
    source += """<option value="nut-vanille-3">Pour 100g</option>
    <div data-table-id="nut-vanille-1"><table>Protéines 22 g</table></div>
    <div data-table-id="nut-vanille-3"><table>Protéines 73,5 g</table></div>"""
    row, = m.parse(source, m.NM, path)
    assert row["proteines_100g"] == 73.5 and row["size"] == "1000g"
    assert row["px_kg_proteine"] == 33.88
    assert core._url_key(row["url"] + "&utm=abc").endswith("?variant=12")


def test_esn_neutral_only():
    path = next(iter(m.PAGES[m.ESN]))
    source = page([{"@type": "ProductGroup", "hasVariant": [
        dict(name=f"Ultrapure Creatine / {flavour} / 500g", offers=offer(m.ESN, path))
        for flavour in ("Neutral", "Fresh Cherry")
    ]}])
    row, = m.parse(source, m.ESN, path)
    assert row["cout_kg_creatine"] == 49.8 and row["en_stock"]


def test_bulk_price_and_stock():
    path = next(iter(m.PAGES[m.BULK]))
    def parse(**changes):
        item = offer(m.BULK, path, sku="BPB-CMON-0000-0250-EU", **changes)
        return m.parse(page({"@graph": [{"sku": "BPB-CMON-0000-EU1", "offers": [item]}]}), m.BULK, path)
    assert not parse(priceCurrency="USD")
    assert not parse(priceValidUntil="2000-01-01")
    assert not parse(url="https://example.org")
    assert not parse(availability="Unknown")
    row, = parse(availability="OutOfStock")
    assert row["size"] == "250g" and row["en_stock"] is False
