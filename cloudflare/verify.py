"""Contrôle HTTP après publication, sans identifiants Cloudflare."""
import argparse
import json
from pathlib import Path
import sqlite3
from time import sleep
from urllib.request import urlopen, Request
from uuid import uuid4


def verify(target):
    production = target == "prod"
    host = "vrai-prix" if production else "vrai-prix-d1-dev"
    base = f"https://{host}.atilago.workers.dev"
    source = Path("cloudflare-dist" if production else "docs") / "api/v1"

    def get(path, d1=True):
        url = base + path + ("&" if "?" in path else "?") + "check=" + uuid4().hex
        with urlopen(Request(url, headers={"Accept-Encoding": "identity", "User-Agent": "VraiPrix-DeployCheck/1.0"}), timeout=15) as response:
            if response.status != 200 or (d1 and response.headers.get("X-VraiPrix-Source") != "d1"):
                raise RuntimeError(f"Source inattendue sur {path}")
            return response.read()

    if production and b"<html" not in get("/", False).lower():
        raise RuntimeError("Accueil absent")
    body = get("/api/v1/prices.json")
    if body != (source / "prices.json").read_bytes():
        raise RuntimeError("Catalogue distant différent du build")
    sites = json.loads(body)["sites"]
    with sqlite3.connect(source / "history.sqlite") as db:
        for site, meta in sites.items():
            day = meta["lastScrape"]
            data = json.loads(get(f"/api/v1/history?site={site}&date={day}"))
            rows = db.execute("SELECT * FROM prices WHERE site=? AND Date=? ORDER BY rowid", (site, day))
            if data["columns"] != [c[0] for c in rows.description] or data["rows"] != list(map(list, rows)):
                raise RuntimeError(f"Historique distant différent pour {site}")
    print(f"{base} · catalogue D1 identique et dernier relevé vérifié pour {len(sites)} marchands")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=["dev", "prod"])
    args = parser.parse_args()
    for attempt in range(5):
        try:
            verify(args.target)
            break
        except (OSError, RuntimeError, ValueError):
            if attempt == 4:
                raise
            sleep(10)
