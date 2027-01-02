from datetime import date, timedelta

import pytest

import daily


def test_access_pause_and_automatic_return(tmp_path, monkeypatch):
    cfg = daily.build.core.HSN_CFG
    monkeypatch.setattr(daily.build, "SITES", [cfg])
    day = date(2027, 1, 2)
    path = tmp_path / "pauses.csv"
    path.write_text("site,next_check\nhsn,2027-01-02\n")
    calls = []
    outcomes = iter([3, 0, 0, 3])
    monkeypatch.setattr(daily, "attempt", lambda c: calls.append(c.slug) or next(outcomes))
    monkeypatch.setattr(daily, "valid_today", lambda c, d: True)
    for offset in range(7):
        assert daily.recheck(day + timedelta(days=offset), path) == 0
    assert calls == ["hsn"]
    assert daily.recheck(day + timedelta(days=7), path) == 0
    assert "hsn" not in path.read_text()
    assert daily.recheck(day + timedelta(days=8), path) == 0
    assert daily.recheck(day + timedelta(days=9), path) == 1
    assert len(calls) == 4
    assert "hsn,2027-01-18" in path.read_text()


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
    pauses = {"hsn": date.today() + timedelta(days=1)}
    monkeypatch.setattr(daily.build, "SITES", [daily.build.core.HSN_CFG])
    assert daily.build.health(pauses) == 0
    monkeypatch.setattr(daily.build, "SITES", [daily.build.core.HSN_CFG, daily.build.mp.MP_CFG])
    assert daily.build.health(pauses) == 1


def test_scheduled_worker_outage_even_with_fallback(tmp_path):
    import json
    from pilot import LIVE

    today = date.today()
    assert set(daily.worker_missing(None, today)) == LIVE
    records = [dict(site=c.slug, day=today.isoformat(), status="ok")
               for c, pages in daily.build.CATALOGUES.items() if c.slug in LIVE for _ in pages]
    source = tmp_path / "records"
    source.write_text(json.dumps(records))
    assert daily.worker_missing(source, today) == []
    records[0]["status"] = "started"
    source.write_text(json.dumps(records))
    assert daily.worker_missing(source, today) == [records[0]["site"]]
