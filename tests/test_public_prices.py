from datetime import date, timedelta
from urllib.error import HTTPError

import pytest

import build
import hsn_tracker as core
import merchants_tracker as m
import public_prices as prices


def offer(source):
    return [dict(name="Créatine", size="500g", price=20, type_produit="creatine",
                 url="https://example.org/a", en_stock=True)]


@pytest.mark.parametrize("code", [403, 429])
def test_refusal_stops_domain_preserves_history_and_other_sites(tmp_path, monkeypatch, capsys, code):
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    output = tmp_path / "outputs"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(prices, "sleep", lambda n: None)
    calls = []

    def fetch(url, use_curl):
        calls.append(url)
        if url == "b":
            raise HTTPError(url, code, "secret-query", {}, None)
        return "ok"

    monkeypatch.setattr(prices, "fetch", fetch)
    core.append_rows(offer(""), m.NM)
    before = m.NM.prices_path.read_bytes()
    result = prices.run({m.NM: {"a": offer, "b": offer, "c": offer}, m.ESN: {"d": offer}})
    assert result == 3 and calls == ["a", "b", "d"]
    assert m.NM.prices_path.read_bytes() == before
    assert len(core.load_rows(m.ESN)) == 1
    assert output.read_text().strip() == f"refused=nutrimuscle:{code}"
    assert "secret-query" not in capsys.readouterr().out


def test_bad_format_not_disguised_as_refusal(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(prices, "fetch", lambda url, use_curl: "unexpected")
    def invalid(source):
        raise ValueError("private details")
    assert prices.run({m.NM: {"a": invalid}, m.ESN: {"d": offer}}) == 1
    assert not m.NM.prices_path.exists() and m.ESN.prices_path.exists()
    assert "private details" not in capsys.readouterr().out


@pytest.mark.parametrize("age,complete,expected", [(1, True, 0), (1, False, 1), (2, True, 1)])
def test_run_250_health(monkeypatch, age, complete, expected):
    sites = [s for s in build.CATALOGUES if s.slug in {"nutripure", "nutrimuscle", "decathlon", "protealpes"}]
    assert len(sites) == 4
    monkeypatch.setattr(build, "SITES", sites)
    monkeypatch.setenv("REFUSED", " ".join(s.slug + ":403" for s in sites))
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    day = (date.today() - timedelta(days=age)).isoformat()

    def rows(site):
        links = list(build.CATALOGUES[site])
        if site == m.NM and not complete:
            links.pop()
        return [{"Date": day, "URL": u + "?variant=12", "Prix (€)": 25} for u in links]

    monkeypatch.setattr(core, "load_rows", rows)
    assert build.health() == expected


def test_yesterday_never_ranked_as_today(monkeypatch, tmp_path):
    import json
    from dataclasses import replace
    cfg = replace(m.NM, slug="sample")
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    monkeypatch.setattr(core, "DOCS_DIR", tmp_path)
    core.append_rows([dict(offer("")[0], type_produit="creatine", cout_kg_creatine=40)], cfg)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    cfg.prices_path.write_text(cfg.prices_path.read_text().replace(date.today().isoformat(), yesterday))
    core.generate_comparatif([cfg])
    page = (tmp_path / core.COMPARATIF_DOCS).read_text(encoding="utf-8")
    def catalogue():
        page = (tmp_path / core.COMPARATIF_DOCS).read_text(encoding="utf-8")
        return json.loads(page.split('id="catalogue" type="application/json">')[1].split('</script>')[0])

    assert f'data-snapshot="{yesterday}"' in page
    assert [o["date"] for o in catalogue()] == [yesterday]
    # La comparaison inclut les relevés récents, mais le classement du jour de l’API reste strict.
    fresh = replace(m.NM, slug="fresh")
    core.append_rows([dict(offer("")[0], type_produit="creatine", cout_kg_creatine=40)], fresh)
    core.generate_comparatif([cfg, fresh])
    assert [o["date"] for o in catalogue()] == [yesterday, date.today().isoformat()]
    api = json.loads(core.generate_api([cfg]).read_text(encoding="utf-8"))
    item = api["products"][0]["sizes"][0]
    assert item["stale"] and not item["inStock"] and item["rank"] is None


def test_recent_merchant_only_last_snapshot(tmp_path, monkeypatch):
    from dataclasses import replace
    import json
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    monkeypatch.setattr(core, "DOCS_DIR", tmp_path)
    cfg = replace(m.NM, slug="snapshot")
    core.append_rows([dict(offer("")[0], cout_kg_creatine=40)], cfg)
    row = core.load_rows(cfg)[0]

    def at(age, name, stock):
        return {**row, "Date": (date.today()-timedelta(days=age)).isoformat(),
                "Produit": name, "En stock": stock}

    for age in [7, 8]:
        rows = [at(age+1, "Disparu", True), at(age+1, "Épuisé", True),
                at(age, "Épuisé", False), at(age, "Présent", True)]
        monkeypatch.setattr(core, "load_rows", lambda cfg: rows)
        core.generate_comparatif([cfg])
        page = (tmp_path / core.COMPARATIF_DOCS).read_text(encoding="utf-8")
        data = json.loads(page.split('id="catalogue" type="application/json">')[1].split('</script>')[0])
        assert [o["name"] for o in data] == (["Présent"] if age == 7 else [])
