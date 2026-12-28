from urllib.parse import urlsplit

import guides
import hsn_tracker as core


def test_common_dates_and_in_stock_only():
    def row(day, product, size, price, stock=True):
        return {"Date": f"2026-02-0{day}", "Taille": size, "URL": f"https://site/{product}",
                "En stock": stock, "Prix/kg protéine (€)": price}
    soy, whey = "isolat-de-proteine-de-soja-2-0", "evowhey-protein"
    rows = [row(1, soy, "2 Kg", 15), row(1, whey, "2kg", 30),
            row(2, soy, "2kg", 10), row(2, whey, "2Kg", 40),
            row(3, soy, "2Kg", 20), row(3, whey, "2Kg", 100, False),
            row(3, whey, "500g", 55), row(4, whey, "2Kg", 50)]
    box = guides.price_box(rows, True)
    assert "02/02/2026" in box and "4,00 fois" in box
    assert "rapport médian est de 3,00" in box
    assert "Aucun relevé commun" in guides.price_box(rows[4:], True)


def test_guides_are_linked_and_cited(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    guides.generate(core)
    index = (tmp_path / "guides.html").read_text(encoding="utf-8")
    for slug, (*_, module) in guides.GUIDES.items():
        name = f"guide-{slug}.html"
        assert name in index
        article = (tmp_path / name).read_text(encoding="utf-8")
        assert "<!--PRICES-->" not in article
        assert 'class="drawing"' in article
        for n, (_, url) in enumerate(module.SOURCES, 1):
            assert urlsplit(url).scheme == "https"
            assert f'href="#source-{n}"' in article
            assert f'id="source-{n}"' in article
