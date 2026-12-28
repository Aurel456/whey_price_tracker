"""Instantané SQLite en lecture seule pour les utilisateurs du comparateur."""
import sqlite3
from contextlib import closing

import hsn_tracker as core


def export_history(sites):
    path = core.DOCS_DIR / "api/v1/history.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    columns = core.PRICE_COLS
    schema = ", ".join(
        f'"{col}" ' + ("REAL" if col in core.NUMERIC_COLS else
                       "INTEGER" if col in core.BOOL_COLS else "TEXT")
        for col in columns
    )
    with closing(sqlite3.connect(tmp)) as db, db:
        db.execute(f"CREATE TABLE prices (site TEXT NOT NULL, {schema})")
        params = ",".join("?" for _ in range(len(columns) + 1))
        for site in sites:
            db.executemany(f"INSERT INTO prices VALUES ({params})", (
                (site.slug, *(core._cast_cell(col, row.get(col)) for col in columns))
                for row in core._read_csv(site.prices_path)
            ))
        db.execute("CREATE INDEX variant ON prices(site, URL, Taille, Date)")
        db.execute("CREATE INDEX daily ON prices(Date, site)")
    tmp.replace(path)
    return path
