"""Stockage CSV, sanity, statut actif/inactif, santé CI et API extension."""
from datetime import date, timedelta

import pytest

import hsn_tracker as core


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    return core.SiteConfig(
        name="Test", brand="Test", site_domain="test.fr", slug="test",
        error_log_path=tmp_path / "errors.log",
        dashboard_docs="d.html", reco_docs="r.html",
    )


def _scraped(name="Whey X", size="1Kg", price="29,90 €", ingredients="lactosérum", **kw):
    return {"name": name, "url": "https://www.test.fr/whey-x", "size": size,
            "price": price, "px_kg": "29,90 €", "ingredients": ingredients,
            "proteines_100g": 80, "px_kg_proteine": 37.38, "type_produit": "whey",
            "categorie": "Whey", "en_stock": True, **kw}


def test_roundtrip_keeps_types(cfg):
    core.append_rows([_scraped(), _scraped(size="2Kg", price="50 €", en_stock=False)], cfg)
    rows = core.load_rows(cfg)
    assert [r["Taille"] for r in rows] == ["1Kg", "2Kg"]
    r = rows[0]
    assert r["Date"] == date.today().isoformat()
    assert r["Prix (€)"] == 29.9 and isinstance(r["Prix (€)"], float)
    assert rows[1]["Prix (€)"] == 50
    assert r["Protéines (g/100g)"] == 80 and isinstance(r["Protéines (g/100g)"], int)
    assert r["En stock"] is True and rows[1]["En stock"] is False
    assert r["Portions"] is None
    assert r["Ingrédients"] == "lactosérum"
    assert list(r) == core.HEADERS


def test_new_column_migrates_header(cfg, monkeypatch):
    core.append_rows([_scraped()], cfg)
    monkeypatch.setattr(core, "HEADERS", core.HEADERS + ["Nouvelle (€)"])
    monkeypatch.setattr(core, "PRICE_COLS", core.PRICE_COLS + ["Nouvelle (€)"])
    core.append_rows([_scraped(size="2Kg")], cfg)
    rows = core.load_rows(cfg)
    assert [r["Taille"] for r in rows] == ["1Kg", "2Kg"]
    assert rows[1]["Prix (€)"] == 29.9  # pas de décalage de colonnes


def test_rerun_same_day_replaces_instead_of_duplicating(cfg):
    # La CI relance un tracker en échec : la 2e écriture du jour ne doit pas doubler.
    core.append_rows([_scraped(), _scraped(size="2Kg", price="50 €")], cfg)
    core.append_rows([_scraped(price="27,00 €")], cfg)  # relance partielle
    rows = core.load_rows(cfg)
    assert sorted((r["Taille"], r["Prix (€)"]) for r in rows) == [("1Kg", 27), ("2Kg", 50)]


def test_empty_ingredients_never_erase_known_ones(cfg):
    core.append_rows([_scraped(ingredients="lactosérum, sucralose")], cfg)
    core.append_rows([_scraped(ingredients="")], cfg)  # échec ponctuel du parsing
    assert {r["Ingrédients"] for r in core.load_rows(cfg)} == {"lactosérum, sucralose"}


def test_ingredients_with_newlines_and_commas(cfg):
    ingr = 'Lactosérum (lait), cacao "maigre";\nédulcorant'
    core.append_rows([_scraped(ingredients=ingr)], cfg)
    assert core.load_rows(cfg)[0]["Ingrédients"] == ingr


def test_sanity_filters_cloudflare_rows(cfg):
    rows = [_scraped(), _scraped(name="Sorry, you have been blocked", price=None)]
    clean, ok, _ = core.sanity_check_rows(rows, cfg)
    assert ok and len(clean) == 1


def test_activity_status():
    today = date(2026, 11, 2)
    latest = {
        ("A", "1kg"): {"Date": today.isoformat()},
        ("B", "1kg"): {"Date": (today - timedelta(days=3)).isoformat()},
        ("C", "1kg"): {"Date": (today - timedelta(days=4)).isoformat()},
        ("D", "1kg"): {"Date": (today - timedelta(days=31)).isoformat()},
    }
    st = core._activity_status(latest)
    assert st[("A", "1kg")]["actif"] and st[("B", "1kg")]["actif"]
    assert not st[("C", "1kg")]["actif"]
    assert ("D", "1kg") not in latest  # supprimé au-delà de 30 jours


def _write_counts(cfg, counts: dict):
    """Écrit un historique avec `n` produits distincts par date."""
    cfg.prices_path.parent.mkdir(exist_ok=True)
    lines = [",".join(core.PRICE_COLS)]
    for d, n in counts.items():
        for i in range(n):
            lines.append(f"{d},P{i},https://x/{i},1kg" + "," * (len(core.PRICE_COLS) - 4))
    cfg.prices_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_health_ok_and_failures(cfg):
    days = {f"2026-10-{d:02d}": 40 for d in range(20, 27)}
    _write_counts(cfg, {**days, "2026-10-27": 39})
    ok, _ = core.health_report([cfg], today="2026-10-27")
    assert ok
    _write_counts(cfg, {**days, "2026-10-27": 20})
    ok, lines = core.health_report([cfg], today="2026-10-27")
    assert not ok and "chute" in lines[-1]
    ok, lines = core.health_report([cfg], today="2026-10-28")
    assert not ok and "aucun relevé" in lines[-1]


def test_url_key_matches_page_variants():
    k = core._url_key("https://www.hsnstore.fr/marques/sport-series/evobasic-whey")
    assert k == "hsnstore.fr/marques/sport-series/evobasic-whey"
    assert core._url_key("https://hsnstore.fr/marques/sport-series/evobasic-whey/?utm=x#top") == k
    assert core._url_key("https://fr.myprotein.com/p/x/impact/10530943/") == "fr.myprotein.com/p/x/impact/10530943"


def test_price_stats():
    pts = [("2026-07-01", 30.0), ("2026-09-01", 25.0), ("2026-10-20", 28.0),
           ("2026-10-21", 28.0), ("2026-11-02", 29.0)]
    st = core._price_stats(pts, "2026-11-02")
    assert st["minAll"] == 25.0 and st["minAllDate"] == "2026-09-01"
    assert st["min30"] == 28.0
    assert st["min90"] == 25.0 and st["max90"] == 29.0
    assert st["since"] == "2026-07-01"
    # Historique en escalier : un point par changement de prix + le dernier jour.
    assert st["history"] == [["2026-09-01", 25.0], ["2026-10-20", 28.0], ["2026-11-02", 29.0]]


def test_promo_check_compares_to_30_day_low():
    """Badge Black Friday : prix de l'événement vs plus bas des 30 jours avant."""
    ev = [{"name": "BF", "start": "2026-11-23", "end": "2026-11-29"}]
    pts = lambda *pp: [{"date": d, "prix": p} for d, p in pp]
    # Baisse réelle sous le plus bas 30 j (59,99), pas seulement sous la médiane.
    real = core._promo_check(pts(("2026-10-01", 40.0), ("2026-11-01", 74.99),
                                 ("2026-11-10", 59.99), ("2026-11-24", 49.95)), ev)
    assert real["real"] and real["ref"] == 59.99 and real["pct"] == -16.7
    # Remise affichée mais même prix qu'au plus bas du mois : fausse promo.
    fake = core._promo_check(pts(("2026-11-05", 20.0), ("2026-11-20", 24.0),
                                 ("2026-11-24", 20.0)), ev)
    assert not fake["real"] and fake["pct"] == 0
    # Hors événement, ou sans historique avant l'événement : pas de badge.
    assert core._promo_check(pts(("2026-11-10", 20.0), ("2026-11-30", 18.0)), ev) is None
    assert core._promo_check(pts(("2026-11-24", 20.0)), ev) is None


def test_site_events_filter_by_slug(monkeypatch):
    monkeypatch.setattr(core, "PROMO_EVENTS", [
        {"name": "A", "start": "2026-01-01", "end": "2026-01-02", "sites": ["hsn"]},
        {"name": "B", "start": "2026-01-01", "end": "2026-01-02", "sites": None},
    ])
    assert [e["name"] for e in core._site_events(core.HSN_CFG)] == ["A", "B"]
    mp = core.SiteConfig(**{**core.HSN_CFG.__dict__, "slug": "myprotein"})
    assert [e["name"] for e in core._site_events(mp)] == ["B"]


def test_price_windows_include_today_once():
    today = date(2026, 3, 1)
    points = [((today - timedelta(days=age)).isoformat(), price)
              for age, price in [(120, 1), (119, 2), (90, 90), (89, 3),
                                 (30, 4), (29, 5), (0, 6)]]
    stats = core._price_stats(points, today.isoformat())
    assert stats["min30"] == 5
    assert (stats["min90"], stats["max90"]) == (3, 6)
    assert stats["history"][0] == list(points[1])
    assert stats["minAll"] == 1


def test_api_tied_prices_share_live_rank(cfg, tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(core, "DOCS_DIR", tmp_path)
    core.append_rows([_scraped(size=f"{i}Kg", px_kg_proteine=cost)
                      for i, cost in enumerate([20, 20, 25], 1)], cfg)
    api = json.loads(core.generate_api([cfg]).read_text(encoding="utf-8"))
    sizes = api["products"][0]["sizes"]
    assert [(s["rank"], s["of"]) for s in sizes] == [(1, 3), (1, 3), (3, 3)]


def test_history_export_rebuild(cfg, tmp_path, monkeypatch):
    from contextlib import closing
    import sqlite3
    from history_export import export_history

    monkeypatch.setattr(core, "DOCS_DIR", tmp_path)
    core.append_rows([_scraped(en_stock=False)], cfg)
    export_history([cfg])
    with closing(sqlite3.connect(export_history([cfg]))) as db:
        assert db.execute('SELECT site, "Prix (€)", "En stock", DDM FROM prices').fetchall() == [
            ("test", 29.9, 0, None)
        ]


def test_missing_ingredients_are_unknown():
    assert core._detect_sweeteners("", "Whey") == []


def test_compare_three_merchants_by_tier(cfg, tmp_path, monkeypatch):
    from dataclasses import replace

    monkeypatch.setattr(core, "DOCS_DIR", tmp_path)
    sites = [replace(cfg, brand=brand, slug=brand.lower()) for brand in ("Alpha", "Beta", "Gamma")]
    for site, price in zip(sites, [50, 51, 60]):
        core.append_rows([_scraped(name="Whey native", px_kg_proteine=price)], site)
    core.append_rows([_scraped(name="Isolat de soja", url="https://www.test.fr/soja", ingredients="protéine de soja",
                               px_kg_proteine=15)], sites[0])
    core.generate_comparatif(sites)
    html = (tmp_path / core.COMPARATIF_DOCS).read_text(encoding="utf-8")
    assert html.count("class='vs-tie'") == 2
    assert "class='vs-lose'>+20%" in html
    assert "data-tier='vegan'" in html
    assert "data-tier='native'" in html
    assert "Un seul marchand" in html


def test_omega_per_capsule(cfg, tmp_path, monkeypatch):
    import sqlite3
    from history_export import export_history
    product = dict(name="Huile de poisson 1000mg", url=core.HSN_FISH_OIL,
                   price=18, size="120 softgels")
    n = {"nutrition": {"epa_mg_dose": 360, "dha_mg_dose": 240}}
    assert core._enrich_row(product.copy(), n, "omega3")["cout_g_epa_dha"] == .5
    assert core._omega_per_capsule("other", 360, 240) == (360, 240)
    assert core._omega_per_capsule(core.HSN_FISH_OIL, 180, 120) == (180, 120)
    core.append_rows([dict(product, **n["nutrition"], type_produit="omega3", cout_g_epa_dha=.25)], cfg)
    assert core.load_rows(cfg)[0]["Coût/g EPA+DHA (€)"] == .5
    monkeypatch.setattr(core, "DOCS_DIR", tmp_path)
    with sqlite3.connect(export_history([cfg])) as db:
        assert db.execute('SELECT "Coût/g EPA+DHA (€)" FROM prices').fetchone() == (.5,)
    assert core._read_csv(cfg.prices_path)[0]["EPA (mg/dose)"] == "360"


def test_stock_windows_exclude_unavailable_and_old_prices(cfg, monkeypatch):
    core.append_rows([_scraped()], cfg)
    row = core.load_rows(cfg)[0]
    rows = []
    for age, cost, stock in [(180, 1, True), (179, 2, True), (90, 3, True),
                             (89, 4, True), (28, 1, False), (1, 1, None), (0, 5, True)]:
        day = (date.today() - timedelta(days=age)).isoformat()
        rows.append({**row, "Date": day, "En stock": stock, "Prix/kg protéine (€)": cost})
    monkeypatch.setattr(core, "load_rows", lambda cfg: rows)
    snapshot = core._site_snapshot(cfg)
    key = row["URL"], row["Taille"], row["Produit"]
    lows = snapshot["lows"][key]
    assert (lows[90]["cost"], lows[90]["days"]) == (4, 2)
    assert (lows[180]["cost"], lows[180]["days"]) == (2, 4)
    assert len(snapshot["recent"][key]) == 1


def test_recover_only_missing_catalogues(cfg, monkeypatch):
    import build

    pages = {"https://www.test.fr/whey-x": None}
    monkeypatch.setattr(build, "CATALOGUES", {cfg: pages})
    calls = []
    monkeypatch.setattr(build.public_prices, "run", lambda sites: calls.extend(sites) or 0)
    with pytest.raises(SystemExit):
        build.recover(["test", "inconnu"])
    core.append_rows([_scraped(url="https://www.test.fr/whey-x?variant=1")], cfg)
    assert build.recover(["test"]) == 0
    assert not calls
    assert not build.complete_snapshot(core.load_rows(cfg), pages, date.today() + timedelta(days=1))
    pages["https://www.test.fr/whey-y"] = None
    assert build.recover(["test", "test"]) == 0
    assert calls == [cfg]
