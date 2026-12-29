"""Export local depuis les deux artefacts du même build, sans requête réseau."""
import argparse
from contextlib import closing
from datetime import date
import hashlib
from itertools import groupby
import json
from pathlib import Path
import sqlite3

SCHEMA = Path(__file__).parent / "cloudflare/schema.sql"


def sql_text(text):
    return "'" + text.replace("'", "''") + "'"


def write_document(out, site, day, count, body, existing, manifest):
    # D1 limite une instruction SQL à 100 ko et une ligne à 2 Mo.
    binary = body.encode()
    if len(binary) > 1_900_000:
        raise ValueError(f"Document D1 trop grand : {site} {day}")
    digest = hashlib.sha256(binary).hexdigest()
    key = site, day
    signature = digest, count, len(binary)
    manifest[key] = signature
    if existing.get(key) == signature:
        return
    prefix = f"{sql_text(site)}, {sql_text(day)}, {count}, '{digest}'"
    value = sql_text(body)
    fragmented = len(value.encode()) > 85_000
    if fragmented:
        for i in range(0, len(body), 18000):
            chunk = sql_text(body[i:i+18000])
            print(f"INSERT OR IGNORE INTO vp_fragments VALUES ('{digest}', {i}, {chunk});", file=out)
        value = ("(SELECT group_concat(body, '') FROM "
                 f"(SELECT body FROM vp_fragments WHERE digest='{digest}' ORDER BY part))")
    print(f"INSERT INTO vp_documents VALUES ({prefix}, {value}) "
          "ON CONFLICT(site, day) DO UPDATE SET body=excluded.body, etag=excluded.etag, "
          "rows_count=excluded.rows_count WHERE vp_documents.etag<>excluded.etag "
          "OR vp_documents.rows_count<>excluded.rows_count "
          "OR length(CAST(vp_documents.body AS BLOB))<>length(CAST(excluded.body AS BLOB));", file=out)
    if fragmented:
        print(f"DELETE FROM vp_fragments WHERE digest='{digest}';", file=out)


def export(source, output, since=None, *, existing=None, manifest=None):
    existing = {} if existing is None else existing
    manifest = {} if manifest is None else manifest
    raw = (source / "prices.json").read_text(encoding="utf-8")
    api = json.loads(raw)
    if api["version"] != 1 or not api["sites"]:
        raise ValueError("Format API inattendu")
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix(".tmp")
    total = 0
    history = (source / "history.sqlite").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(history, uri=True)) as db, tmp.open("w", encoding="utf-8", newline="") as out:
        latest = dict(db.execute("SELECT site, max(Date) FROM prices GROUP BY site"))
        if latest != {slug: meta["lastScrape"] for slug, meta in api["sites"].items()}:
            raise ValueError("Les dates de l’API et de l’historique divergent")
        print(SCHEMA.read_text(encoding="utf-8"), file=out)
        cursor = db.execute("SELECT * FROM prices WHERE Date >= ? ORDER BY site, Date, rowid",
                            (since.isoformat() if since else "",))
        columns = [field[0] for field in cursor.description]
        for (site, day), records in groupby(cursor, lambda r: r[:2]):
            date.fromisoformat(day)
            rows = list(records)
            body = json.dumps(dict(columns=columns, rows=rows), ensure_ascii=False,
                              allow_nan=False, separators=(",", ":"))
            write_document(out, site, day, len(rows), body, existing, manifest)
            total += len(rows)
        # L'extension retrouve exactement les octets de prices.json.
        write_document(out, "_api", "current", len(api["products"]), raw, existing, manifest)
    tmp.replace(output)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--since", type=date.fromisoformat, help="Premier jour inclus, AAAA-MM-JJ")
    args = parser.parse_args()
    print(export(Path("docs/api/v1"), Path("exports/d1.sql"), args.since), "relevés exportés")
