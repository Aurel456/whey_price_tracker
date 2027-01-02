"""Planification persistante des sources dont l'accès est intermittent."""
import csv
import json
from pathlib import Path
from datetime import date, timedelta
import os
import subprocess
import sys

import build

RECHECK = {"nutripure", "nutrimuscle", "decathlon", "protealpes"}
STATE = build.core.DATA_DIR / "collection_pauses.csv"


def hsn_today():
    cfg = build.core.HSN_CFG
    if build.core.health_report([cfg])[0]:
        print("HSN · relevé du jour déjà validé")
        return 0
    code = subprocess.run([sys.executable, "hsn_tracker.py"], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode
    if code or not build.core.health_report([cfg])[0]:
        print(f"::error::HSN · collecte quotidienne incomplète (code {code})")
        return code or 1
    print("HSN · relevé du jour validé")
    return 0


def attempt(cfg):
    return build.public_prices.run({cfg: build.CATALOGUES[cfg]})


def valid_today(cfg, today):
    if cfg in build.CATALOGUES:
        return build.complete_snapshot(build.core.load_rows(cfg), build.CATALOGUES[cfg], today)
    return build.core.health_report([cfg], today.isoformat())[0]


def recheck(today, path):
    with path.open(encoding="utf-8") as f:
        paused = {row["site"]: date.fromisoformat(row["next_check"]) for row in csv.DictReader(f)}
    if not paused.keys() <= RECHECK:
        raise ValueError("Marchand inconnu dans les pauses")
    failed = False
    for cfg in build.SITES:
        site = cfg.slug
        if site not in RECHECK or paused.get(site, today) > today:
            continue
        try:
            status = attempt(cfg)
            if status == 3:
                # Alerter une fois si un marchand rétabli devient inaccessible.
                if site not in paused:
                    print(f"::error::{cfg.brand} · nouvel accès refusé")
                    failed = True
                paused[site] = today + timedelta(days=7)
                print(f"::warning::{cfg.brand} · accès refusé, prochain essai le {paused[site]}")
            elif status == 0 and valid_today(cfg, today):
                paused.pop(site, None)
                print(f"{cfg.brand} · collecte quotidienne active")
            else:
                print(f"::error::{cfg.brand} · collecte incomplète (code {status})")
                failed = True
        except Exception as error:
            print(f"::error::{cfg.brand} · {type(error).__name__}")
            failed = True
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["site", "next_check"])
        writer.writerows(sorted(paused.items()))
    return int(failed)


def regular_catalogues(today):
    return {cfg: pages for cfg, pages in build.CATALOGUES.items()
            if cfg.slug not in RECHECK and (cfg.slug not in build.WEEKLY or today.weekday() == 0)}


def worker_missing(source, today):
    """Un secours Python réussi ne doit pas masquer une panne de la collecte D1."""
    records = json.loads(Path(source).read_text(encoding="utf-8")) if source else []
    return [cfg.slug for cfg, pages in regular_catalogues(today).items()
            if sum(r["site"] == cfg.slug and r["day"] == today.isoformat()
                    and r["status"] == "ok" for r in records) != len(pages)]


if __name__ == "__main__":
    if sys.argv[1:] == ["hsn"]:
        sys.exit(hsn_today())
    if sys.argv[1:] == ["regular"]:
        sys.exit(build.public_prices.run(regular_catalogues(date.today())))
    if sys.argv[1:] == ["check"]:
        with STATE.open(encoding="utf-8") as f:
            pauses = {r["site"]: date.fromisoformat(r["next_check"]) for r in csv.DictReader(f)}
        status = build.health({s: d for s, d in pauses.items() if s in RECHECK and d > date.today()})
        if os.getenv("GITHUB_EVENT_NAME") == "schedule":
            missing = worker_missing(os.getenv("VP_COLLECTION"), date.today())
            if missing:
                print("::error::Collecte Cloudflare incomplète pour " + ", ".join(missing))
                status = 1
        sys.exit(status)
    if sys.argv[1:] != ["recheck"]:
        sys.exit("Utiliser regular, recheck ou check")
    # Seul le processus regular fournit le champ refused au workflow.
    os.environ.pop("GITHUB_OUTPUT", None)
    sys.exit(recheck(date.today(), STATE))
