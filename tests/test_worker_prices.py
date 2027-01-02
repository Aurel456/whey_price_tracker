from datetime import date
import json
from urllib.error import HTTPError

import pytest

import worker_prices as wp
from pilot import LIVE, manifest


def test_catalogue_and_slot_count():
    pages = manifest(True)
    assert {p["site"] for p in pages} == LIVE
    assert len(pages) <= 14


def test_records_complete_and_today_only(monkeypatch):
    cfg = wp.core.HSN_CFG
    link = "https://example.org/a"
    pages = {link: None}
    values = [dict(url=link, price=16, size="500g", stock=False, limited=False)]
    entry = dict(site=cfg.slug, day=date.today().isoformat(), status="ok", rows_json=json.dumps(values))
    ref = {"Date":"2026-01-01","URL":link,"Produit":"Isolat","Taille":"500g",
           "Protéines (g/100g)":80,"Type produit":"whey"}
    monkeypatch.setattr(wp.core, "load_rows", lambda cfg: [ref])
    monkeypatch.setattr(wp.core, "sanity_check_rows", lambda rows, cfg: (rows, True, "ok"))
    row, = wp.convert(cfg, pages, [entry])
    assert row["price"] == 16 and row["px_kg_proteine"] == 40
    assert row["en_stock"] is False
    assert wp.convert(cfg, pages, [dict(entry, day="2000-01-01")]) is None
    with pytest.raises(HTTPError):
        wp.convert(cfg, pages, [dict(entry, status="http-403")])
    for change in [dict(status="started"), dict(rows_json="[]"),
                   dict(rows_json=json.dumps([dict(values[0], price=-1)]))]:
        with pytest.raises(ValueError):
            wp.convert(cfg, pages, [dict(entry, **change)])


def test_weekly_manifest():
    assert {p["site"] for p in manifest(True) if p.get("weekly")} == {"krc", "raptor", "amnutrition"}
