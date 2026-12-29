"""Contrôle du Worker local uniquement, sur les artefacts du build courant."""
from contextlib import closing
from itertools import groupby
import json
from pathlib import Path
import sqlite3
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, ProxyHandler, Request

BASE = "http://127.0.0.1:8787/api/v1/"
SOURCE = Path("docs/api/v1")
client = build_opener(ProxyHandler({}))


def request(path, status=200, **kwargs):
    try:
        response = client.open(Request(BASE + path, **kwargs), timeout=5)
    except HTTPError as exc:
        response = exc
    with response:
        if response.code != status:
            raise RuntimeError(f"{path} · HTTP {response.code}, attendu {status}")
        return response.read(), response.headers


def check():
    for attempt in range(40):
        try:
            body, headers = request("prices.json")
            break
        except URLError:
            if attempt == 39:
                raise
            sleep(.5)
    assert body == (SOURCE / "prices.json").read_bytes()
    assert request("prices.json", 304, headers={"If-None-Match": headers["ETag"]})[0] == b""
    assert request("prices.json", method="HEAD")[0] == b""
    request("prices.json", 405, method="POST")
    request("history?site=hsn&date=2026-02-31", 400)
    request("history?site=unknown&date=2000-01-01", 404)
    request("history?site=_api&date=current", 400)
    count = 0
    with closing(sqlite3.connect(SOURCE / "history.sqlite")) as db:
        cursor = db.execute("SELECT * FROM prices ORDER BY site, Date, rowid")
        fields = [c[0] for c in cursor.description]
        for (site, day), records in groupby(cursor, lambda r: r[:2]):
            data = json.loads(request(f"history?site={site}&date={day}")[0])
            assert data["columns"] == fields and data["rows"] == [list(r) for r in records], (site, day)
            count += len(data["rows"])
    print(f"Catalogue identique et {count} lignes vérifiées")


if __name__ == "__main__":
    check()
