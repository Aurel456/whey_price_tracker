"""Parcours sur les pages générées, sans appel aux marchands."""
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

import hsn_tracker as core


def test_compare_mobile_and_favorites(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    cfg = core.HSN_CFG
    core.append_rows([
        dict(name=name, url=f"https://example.org/{i}", size="1Kg", price=24,
             type_produit="whey", ingredients=ingredient, categorie="Whey",
             proteines_100g=80, px_kg_proteine=30, en_stock=True)
        for i, (name, ingredient) in enumerate([
            ("Whey concentrée", "lactosérum"), ("Isolat de soja", "protéine de soja")
        ])
    ], cfg)
    core.generate_comparatif([cfg])
    core.generate_recommendations(cfg=cfg)
    with sync_playwright() as pw:
        exe = shutil.which("chromium") or pw.chromium.executable_path
        if not Path(exe).exists():
            pytest.skip("Chromium absent")
        browser = pw.chromium.launch(executable_path=exe)
        page = browser.new_page(viewport={"width": 320, "height": 800})
        page.set_default_timeout(3000)
        page.route("**/*", lambda route: route.abort())
        for file in ("index.html", cfg.reco_docs):
            page.route(f"https://localhost/{file}", lambda route:
                       route.fulfill(path=tmp_path / route.request.url.split("/")[-1]))
        noon = datetime.combine(date.today(), datetime.min.time(), timezone.utc) + timedelta(hours=12)
        page.clock.set_fixed_time(noon)
        page.goto("https://localhost/index.html")
        assert page.inner_text("#amount") == "2 / 2 formats en stock"
        assert page.get_attribute('[data-range=""]', "aria-pressed") == "true"
        assert page.locator("#tier button svg").count() == 3
        for window in (90, 180):
            page.click(f'[data-window="{window}"]')
            assert "1 relevé" in page.locator(".low").first.inner_text()
        assert page.evaluate("document.documentElement.scrollWidth") <= 320
        page.click('[data-window="0"]')
        page.clock.set_fixed_time(noon + timedelta(days=1))
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        assert page.inner_text("#amount") == "2 / 2 · 2 à vérifier"
        assert page.locator(".offer .age.late").count() == 2
        page.check("#today-only")
        assert page.locator(".offer").count() == 0
        assert page.inner_text('[data-category="whey"] span') == "0"
        page.uncheck("#today-only")
        for age, expected in [(3, "late"), (4, "old"), (7, "old"), (8, None), (1, "late")]:
            page.clock.set_fixed_time(noon + timedelta(days=age))
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            if expected:
                assert page.locator(".offer .age." + expected).count() == 2
            else:
                assert page.locator(".offer").count() == 0
                assert page.locator("#results a[href='#sites']").count() == 1
        assert page.inner_text('[data-window="0"]') == "Dernier prix"
        assert "à vérifier" in page.inner_text("#freshness")
        assert page.locator(".offer").count() == 2
        page.click('[data-range="basique"]')
        page.fill("#find-offer", "introuvable")
        assert page.inner_text("#amount") == "Aucun format"
        page.click("#clear")
        assert page.locator(".offer").count() == 2
        page.click('[data-range="basique"]')
        page.fill("#find-offer", "soja")
        page.click(".found")
        page.click("#portion")
        assert "0,90" in page.inner_text(".truecost")
        page.click(".like")
        page.reload()
        page.click(".vp-fav")
        assert "soja" in page.inner_text("#my-list")
        page.goto("https://localhost/" + cfg.reco_docs)
        buttons = page.locator(".reco-cat").all()
        assert len(buttons) == 3
        boxes = [btn.bounding_box() for btn in buttons]
        assert all(a["x"] + a["width"] <= b["x"] for a, b in zip(boxes, boxes[1:]))
        assert boxes[-1]["x"] + boxes[-1]["width"] <= 320
        browser.close()
