from datetime import date, timedelta

import pytest

import daily


def test_access_pause_and_automatic_return(tmp_path, monkeypatch):
    cfg = daily.build.NP_CFG
    monkeypatch.setattr(daily.build, "SITES", [cfg])
    day = date(2027, 1, 2)
    path = tmp_path / "pauses.csv"
    path.write_text("site,next_check\nnutripure,2027-01-02\n")
    calls = []
    outcomes = iter([3, 0, 0, 3])
    monkeypatch.setattr(daily, "attempt", lambda c: calls.append(c.slug) or next(outcomes))
    monkeypatch.setattr(daily, "valid_today", lambda c, d: True)
    for offset in range(7):
        assert daily.recheck(day + timedelta(days=offset), path) == 0
    assert calls == ["nutripure"]
    assert daily.recheck(day + timedelta(days=7), path) == 0
    assert "nutripure" not in path.read_text()
    assert daily.recheck(day + timedelta(days=8), path) == 0
    assert daily.recheck(day + timedelta(days=9), path) == 1
    assert len(calls) == 4
    assert "nutripure,2027-01-18" in path.read_text()


@pytest.mark.parametrize("status", [0, 1])
def test_bad_data_not_treated_as_refusal(monkeypatch, tmp_path, status):
    cfg = daily.build.NP_CFG
    monkeypatch.setattr(daily.build, "SITES", [cfg, daily.build.mp.MP_CFG])
    path = tmp_path / "pauses.csv"
    path.write_text("site,next_check\n")
    calls = []
    monkeypatch.setattr(daily, "attempt", lambda c: calls.append(c.slug) or status)
    monkeypatch.setattr(daily, "valid_today", lambda c, d: False)
    assert daily.recheck(date.today(), path) == 1
    assert calls == ["nutripure"]
    assert path.read_text() == "site,next_check\n"


def test_pauses_do_not_hide_missing_active_site(monkeypatch, tmp_path):
    monkeypatch.setattr(daily.build.core, "DATA_DIR", tmp_path)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.delenv("REFUSED", raising=False)
    pauses = {"nutripure": date.today() + timedelta(days=1)}
    monkeypatch.setattr(daily.build, "SITES", [daily.build.NP_CFG])
    assert daily.build.health(pauses) == 0
    monkeypatch.setattr(daily.build, "SITES", [daily.build.NP_CFG, daily.build.mp.MP_CFG])
    assert daily.build.health(pauses) == 1


def test_scheduled_worker_outage_even_with_fallback(tmp_path):
    import json
    from pilot import LIVE

    today = date(2027, 1, 4)  # lundi
    assert set(daily.worker_missing(None, today)) == LIVE
    records = [dict(site=c.slug, day=today.isoformat(), status="ok")
               for c, pages in daily.build.CATALOGUES.items() if c.slug in LIVE for _ in pages]
    source = tmp_path / "records"
    source.write_text(json.dumps(records))
    assert daily.worker_missing(source, today) == []
    records[0]["status"] = "started"
    source.write_text(json.dumps(records))
    assert daily.worker_missing(source, today) == [records[0]["site"]]


def test_weekly_fallback_and_alerts():
    monday = date(2027, 1, 4)
    for offset in range(8):
        day = monday + timedelta(days=offset)
        expected = {"bulk", "esn"}
        if offset in (0, 7):
            expected |= {"krc", "raptor", "amnutrition"}
        assert {c.slug for c in daily.regular_catalogues(day)} == expected
        assert set(daily.worker_missing(None, day)) == expected
    rows = [{"URL": "a", "Date": monday.isoformat(), "Prix (€)": 15}]
    sunday = monday + timedelta(days=6)
    assert daily.build.weekly_snapshot(rows, ["a"], sunday) == monday
    assert daily.build.weekly_snapshot(rows, ["a", "b"], sunday) is None
    assert daily.build.weekly_snapshot(rows, ["a"], sunday + timedelta(days=1)) is None


def test_hsn_daily_refusal_keeps_next_day_eligible(monkeypatch):
    from types import SimpleNamespace
    assert "hsn" not in daily.RECHECK
    monkeypatch.setattr(daily.build.core, "health_report", lambda sites: (False, []))
    monkeypatch.setattr(daily.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=3))
    assert daily.hsn_today() == 3
    monkeypatch.setattr(daily.build.core, "health_report", lambda sites: (True, []))
    assert daily.hsn_today() == 0


def test_comparator_requires_same_variant_day_and_price():
    import json
    row = dict(brand="ESN", url="https://fr.esn.com/a?variant=1", size="250g", price=15, date="2027-01-02")
    html = '<script id="catalogue" type="application/json">' + json.dumps([row]) + '</script>'
    daily.build.check_catalogue(html, {"products": [{"sizes": [row]}]})
    for change in (dict(url="https://fr.esn.com/a?variant=2"), dict(date="2027-01-01"), dict(price=12)):
        with pytest.raises(ValueError):
            daily.build.check_catalogue(html, {"products": [{"sizes": [dict(row, **change)]}]})
