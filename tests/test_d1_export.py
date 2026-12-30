import json
import sqlite3
from datetime import date

import pytest

from d1_export import export


def prepare(tmp_path):
    with sqlite3.connect(tmp_path / "history.sqlite") as db:
        db.execute("CREATE TABLE prices(site TEXT, Date TEXT, Produit TEXT, prix REAL)")
        db.executemany("INSERT INTO prices VALUES(?,?,?,?)", [
            ("hsn", "2026-01-01", "L'isolat", 20),
            ("hsn", "2026-01-01", "L'isolat", 21),
            ("hsn", "2026-01-02", None, None),
        ])
    body = json.dumps(dict(version=1, sites={"hsn": {"lastScrape": "2026-01-02"}},
                           products=["Café d'été 🍫" * 8000]), ensure_ascii=False)
    (tmp_path / "prices.json").write_text(body, encoding="utf-8")
    return body


def test_repeated_import_preserves_catalog_and_history(tmp_path):
    body = prepare(tmp_path)
    out = tmp_path / "test.sql"
    assert export(tmp_path, out) == 3
    sql = out.read_text(encoding="utf-8")
    assert max(len(line.encode()) for line in sql.splitlines()) < 100000
    with sqlite3.connect(":memory:") as db:
        for _ in range(2):
            db.executescript(sql)
        assert db.execute("SELECT COUNT(*) FROM vp_fragments").fetchone()[0] == 0
        assert db.execute("SELECT body FROM vp_documents WHERE site='_api'").fetchone()[0] == body
        assert db.execute("SELECT sum(rows_count) FROM vp_documents WHERE site='hsn'").fetchone()[0] == 3
        first = db.execute("SELECT body FROM vp_documents WHERE day='2026-01-01'").fetchone()[0]
        assert [r[-1] for r in json.loads(first)["rows"]] == [20, 21]
        with sqlite3.connect(tmp_path / "history.sqlite") as src:
            src.execute("UPDATE prices SET prix=23 WHERE Date='2026-01-02'")
        assert export(tmp_path, out, date(2026, 1, 2)) == 1
        db.executescript(out.read_text(encoding="utf-8"))
        assert db.execute("SELECT body FROM vp_documents WHERE day='2026-01-01'").fetchone()[0] == first
        assert db.execute("SELECT json_extract(body, '$.rows[0][3]') FROM vp_documents WHERE day='2026-01-02'").fetchone()[0] == 23


def test_refuse_unmatched_build(tmp_path):
    prepare(tmp_path)
    with sqlite3.connect(tmp_path / "history.sqlite") as db:
        db.execute("DELETE FROM prices WHERE Date='2026-01-02'")
    with pytest.raises(ValueError, match="divergent"):
        export(tmp_path, tmp_path / "test.sql")


def test_sync_initial_noop_correction_and_incomplete_source(tmp_path):
    from d1_sync import sync
    from pathlib import Path

    prepare(tmp_path)
    with sqlite3.connect(":memory:") as mirror:
        mirror.row_factory = sqlite3.Row

        def execute(flag, arg):
            if flag == "--command" and arg.startswith("CREATE"):
                mirror.executescript(arg)
                return
            if flag == "--command":
                return [{"results": mirror.execute(arg).fetchall()}]
            mirror.executescript(Path(arg).read_text(encoding="utf-8"))

        assert sync(tmp_path, tmp_path, execute) == 3
        assert sync(tmp_path, tmp_path, execute) == 0
        with sqlite3.connect(tmp_path / "history.sqlite") as db:
            db.execute("UPDATE prices SET prix=19 WHERE prix=20")
        assert sync(tmp_path, tmp_path, execute) == 1
        assert mirror.execute("SELECT json_extract(body,'$.rows[0][3]') FROM vp_documents "
                              "WHERE day='2026-01-01'").fetchone()[0] == 19
        with sqlite3.connect(tmp_path / "history.sqlite") as db:
            db.execute("DELETE FROM prices WHERE Date='2026-01-01'")
        with pytest.raises(ValueError, match="absents"):
            sync(tmp_path, tmp_path, execute)
        assert mirror.execute("SELECT count(*) FROM vp_documents").fetchone()[0] == 3


def test_remote_must_match_development_database(tmp_path):
    from d1_sync import remote_config
    uid = "12345678-4321-1234-1234-123456789012"
    prod = dict(name="vrai-prix", uuid=uid)
    with pytest.raises(ValueError):
        remote_config(tmp_path, [prod])
    cfg = remote_config(tmp_path, [dict(name="vrai-prix-dev", uuid=uid)])
    assert uid in cfg.read_text(encoding="utf-8")


def test_wrangler_error_only_reports_safe_diagnostics(monkeypatch):
    import subprocess
    from d1_sync import run

    def fail(*args, **kwargs):
        return subprocess.CompletedProcess([], 1, '{"error":{"code":10000,"text":"Authentication error"}}',
                                           "https://example.org?token=private")

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(RuntimeError) as err:
        run("execute", "--file", "delta.sql")
    assert str(err.value) == "Wrangler D1 import SQL (1) · 10000, authentication"


def test_import_progress_requires_readback(tmp_path, monkeypatch):
    import subprocess
    from d1_sync import run, sync

    def progress(*args, **kwargs):
        return subprocess.CompletedProcess([], 0, 'Uploading…\n[{"success":true}]', "")

    monkeypatch.setattr(subprocess, "run", progress)
    prepare(tmp_path)

    def no_write(flag, value):
        if flag == "--file":
            return run("execute", flag, value)
        return [{"results": []}]

    with pytest.raises(RuntimeError, match="Écart après import"):
        sync(tmp_path, tmp_path, no_write)
    with pytest.raises(json.JSONDecodeError):
        run("execute", "--command", "SELECT 1")


def test_production_requires_main_and_separate_database(tmp_path, monkeypatch):
    import d1_sync
    monkeypatch.setenv("GITHUB_REF", "refs/heads/migration/cloudflare-d1")
    with pytest.raises(RuntimeError, match="main"):
        d1_sync.prepare_remote(True)
    dev = dict(name="vrai-prix-dev", uuid="12345678-4321-1234-1234-123456789012")
    prod = dict(name="vrai-prix-prod", uuid="32345678-4321-1234-1234-123456789012")
    with pytest.raises(ValueError):
        d1_sync.remote_config(tmp_path, [dev], True)
    cfg = d1_sync.remote_config(tmp_path, [dev, prod], True).read_text()
    assert prod["uuid"] in cfg and dev["uuid"] not in cfg
    assert 'name = "vrai-prix"' in cfg and 'binding = "ASSETS"' in cfg
