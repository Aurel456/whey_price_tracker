"""Importer uniquement des prix et stocks vérifiés du jour pour les formats connus."""
from datetime import date
import json
import os
from pathlib import Path
from urllib.error import HTTPError

import d1_sync
import hsn_tracker as core


def read_remote():
    if os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise RuntimeError("Lecture de production réservée à main")
    config = d1_sync.remote_config(d1_sync.CONFIG.parent, d1_sync.run("list"), True)
    sql = "SELECT day,site,status,rows_json FROM vp_collection WHERE day=date('now')"
    rows = d1_sync.run("execute", "DB", "--config", str(config), "--remote", "--command", sql)
    for row in rows[0]["results"]:
        if row["status"] != "ok":
            print("::warning::Collecte D1 incomplète pour", row["site"], row["status"])
    Path(os.environ["VP_COLLECTION"]).write_text(json.dumps(rows[0]["results"]), encoding="utf-8")


def convert(cfg, pages, records):
    observed = [r for r in records if r["site"] == cfg.slug and r["day"] == date.today().isoformat()]
    for record in observed:
        if record["status"] in ("http-403", "http-429"):
            raise HTTPError("", int(record["status"][-3:]), "Refus Worker", {}, None)
    if not observed:
        return None
    if len(observed) != len(pages) or any(r["status"] != "ok" for r in observed):
        raise ValueError("Relevé Cloudflare incomplet")
    history = core.load_rows(cfg)
    latest = max(r["Date"] for r in history)
    known = {(r["URL"], r["Taille"]): r for r in history if r["Date"] == latest}
    rows = []
    for record in observed:
        for item in json.loads(record["rows_json"]):
            url, size, price = item["url"], item["size"], item["price"]
            old = known.pop((url, size))
            if url.partition("?")[0] not in pages or type(price) not in (float, int) or not 0 < price < 10000:
                raise ValueError("Prix ou référence invalide")
            if type(item["stock"]) is not bool or type(item["limited"]) is not bool:
                raise ValueError("Stock invalide")
            kind = old["Type produit"]
            if kind not in ("whey", "creatine"):
                raise ValueError("Famille inattendue")
            nutrition = {}
            if kind == "whey":
                protein = old["Protéines (g/100g)"]
                if not 0 < protein <= 100:
                    raise ValueError("Protéines absentes")
                nutrition["proteines_100g"] = protein
            row = dict(name=old["Produit"], size=size, url=url, price=price,
                       en_stock=item["stock"], vente_limitee=cfg.slug == "krc" and item["limited"],
                       px_kg=round(price / core._parse_size_kg(size), 2))
            rows.append(core._enrich_row(row, {"nutrition": nutrition}, kind))
    if known or not rows:
        raise ValueError("Formats manquants")
    clean, ok, reason = core.sanity_check_rows(rows, cfg)
    if not ok or len(clean) != len(rows):
        raise ValueError(reason)
    return rows


def import_site(cfg, pages):
    source = os.environ.get("VP_COLLECTION")
    if not source or not Path(source).is_file():
        return None
    records = json.loads(Path(source).read_text(encoding="utf-8"))
    rows = convert(cfg, pages, records)
    if rows:
        core.append_rows(rows, cfg)
        return len(rows)


if __name__ == "__main__":
    read_remote()
