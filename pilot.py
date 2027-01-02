"""Essai isolé de la collecte Workers Free, sans publication de prix."""
import json
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen, Request
from urllib.error import HTTPError, URLError

import build
import d1_sync
import hsn_tracker as core
from krc_raptor import KRC_LABELS

DIR = Path("cloudflare")
CONFIG = DIR / "pilot.generated.toml"
TABLE = """CREATE TABLE IF NOT EXISTS vp_collection (
 day TEXT NOT NULL, site TEXT NOT NULL, idx INTEGER NOT NULL,
 status TEXT NOT NULL, rows_json TEXT, PRIMARY KEY(day,idx))"""


LIVE = {'krc', 'raptor', 'esn', 'bulk', 'amnutrition'}


def manifest(live=False):
    pages = []
    for cfg, catalogue in build.CATALOGUES.items():
        if live and cfg.slug not in LIVE:
            continue
        rows = core.load_rows(cfg)
        latest = max(r["Date"] for r in rows)
        for url in catalogue:
            formats = [dict(url=r["URL"], size=r["Taille"]) for r in rows
                       if r["Date"] == latest and r["URL"].partition("?")[0].rstrip("/") == url.rstrip("/")]
            if not formats or not url.startswith("https://"):
                raise ValueError(f"{cfg.slug} · référence incomplète")
            page = dict(site=cfg.slug, url=url, formats=formats)
            if live and cfg.slug in build.WEEKLY:
                page["weekly"] = True
            if cfg.slug == "krc":
                page["label"] = KRC_LABELS[url.split("/")[-1]][1]
            pages.append(page)
    return pages


def configure(remote, live=False):
    pages = manifest(live)
    if live and len(pages)>14:
        raise ValueError("Planning à étendre avant de déployer")
    (DIR / "pages.generated.mjs").write_text("export default " + json.dumps(pages) + ";\n")
    config = d1_sync.prepare_remote(live) if remote else (
        DIR / "deploy.toml" if live else d1_sync.CONFIG)
    if live:
        content = config.read_text().split("[assets]")[0]
        content = content.replace('name = "vrai-prix"', 'name = "vrai-prix-collecte"')
        content = content.replace('workers_dev = true', 'workers_dev = false')
        content = content.replace('../cloudflare/worker.mjs', 'scheduled.mjs')
        content += '\n[triggers]\ncrons = ["0-14 10,11 * * *"]\n'
    else:
        content = config.read_text().replace('main = "worker.mjs"', 'main = "pilot.mjs"')
        content = content.replace('"vrai-prix-d1-dev"', '"vrai-prix-collecte-dev"')
        content += f'\n[vars]\nEXPIRES = "{int(time.time()+900)*1000}"\n'
    CONFIG.write_text(content)
    d1_sync.run("execute", "DB", "--config", str(CONFIG), "--remote" if remote else "--local",
                "--command", TABLE if live else TABLE.replace("vp_collection", "vp_pilot"))


def deploy():
    # Clé éphémère locale au processus, absente des arguments et du dépôt.
    token = secrets.token_hex(32)
    with TemporaryDirectory() as tmp:
        secret = Path(tmp) / ".env"
        secret.write_text("PROBE=" + token)
        subprocess.run(["wrangler", "deploy", "--config", str(CONFIG),
                        "--secrets-file", str(secret)], check=True)
    time.sleep(8)
    base = "https://vrai-prix-collecte-dev.atilago.workers.dev/probe/"
    stopped = set()
    for i, page in enumerate(manifest()):
        site = page["site"]
        if site in stopped:
            continue
        req = Request(base + str(i), method="POST",
                      headers={"Authorization": "Bearer " + token, "User-Agent": "VraiPrix-DeployCheck/1.0"})
        try:
            with urlopen(req, timeout=30) as resp:
                result = json.load(resp)
            print(site, i, result["status"], result.get("count", 0), flush=True)
            if result["status"] != "ok":
                stopped.add(site)
        except (HTTPError, URLError, TimeoutError) as exc:
            print(site, i, "worker", getattr(exc, "code", "network"))
            stopped.add(site)
        time.sleep(1.5)


def validate():
    import worker_prices
    config = d1_sync.prepare_remote(False)
    sql = "SELECT day,site,status,rows_json FROM vp_pilot WHERE day=date('now')"
    rows = d1_sync.run("execute", "DB", "--remote", "--config", str(config),
                       "--command", sql)[0]["results"]
    for cfg, catalogue in build.CATALOGUES.items():
        if cfg.slug not in LIVE:
            continue
        prices = worker_prices.convert(cfg, catalogue, rows)
        if not prices:
            raise ValueError(f"{cfg.slug} absent")
        print(cfg.slug, len(prices), "formats validés sans écriture")


def report():
    sql = """SELECT site,status,count(*) AS pages,sum(json_array_length(rows_json)) AS formats
             FROM vp_pilot WHERE day=(SELECT max(day) FROM vp_pilot) GROUP BY site,status"""
    rows = d1_sync.run("execute", "DB", "--remote", "--config", str(CONFIG),
                       "--command", sql)[0]["results"]
    if not rows:
        raise RuntimeError("Aucun résultat dans la base de test")
    for row in rows:
        print(row)


if __name__ == "__main__":
    import sys
    mode, = sys.argv[1:]
    {"validate": validate, "local-live": lambda: configure(False, True), "production": lambda: configure(True, True), "local": lambda: configure(False), "prepare": lambda: configure(True),
     "deploy": deploy, "report": report}[mode]()
