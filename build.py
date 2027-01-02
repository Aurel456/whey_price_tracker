"""
Build du site + contrôles
=========================
Seul module qui connaît TOUS les sites (les trackers ne connaissent que le leur,
et hsn_tracker ne peut pas importer myprotein_tracker sans cycle). Il régénère
docs/ entièrement depuis data/ — aucun scraping.

Usage:
    python build.py            # toutes les pages + l'API JSON de l'extension
    python build.py --cloudflare  # Worker statique dans cloudflare-dist/
    python build.py --catalogues  # collecte des neuf catalogues fixes
    python build.py --recover nutripure decathlon  # fiches manquantes du jour par marchand
    python build.py --health   # bilan des relevés du jour, exit 1 si anomalie
    python build.py --excel    # exporte l'historique de chaque site en .xlsx (exports/)
"""

from datetime import date, timedelta
import os
import sys

import guides
import merchants_tracker
import nutripure_tracker
import public_prices
import decathlon_tracker
import krc_raptor
import protealpes_am
import hsn_tracker as core
import myprotein_tracker as mp

from nutripure_tracker import NP_CFG
from history_export import export_history

CATALOGUES = {}
for tracker in (krc_raptor, nutripure_tracker, merchants_tracker, decathlon_tracker, protealpes_am):
    CATALOGUES.update(tracker.catalogues())
    core.SITE_BLURBS.update(getattr(tracker, "BLURBS", {}))
SITES = [core.HSN_CFG, mp.MP_CFG, *CATALOGUES]


def build_site() -> None:
    for cfg in SITES:
        core.generate_dashboard(cfg=cfg)   # écrit aussi la page reco du site
    core.generate_comparatif(SITES)
    core.generate_api(SITES)
    export_history(SITES)
    guides.generate(core, SITES)


def complete_snapshot(rows, pages, day):
    expected = {url.rstrip("/") for url in pages}
    urls = {r["URL"].partition("?")[0].rstrip("/") for r in rows
            if r["Date"] == day.isoformat() and r["URL"] and (r["Prix (€)"] or 0) > 0}
    return bool(expected) and expected <= urls


def recover(slugs):
    """Reprendre les catalogues incomplets, sans mélanger plusieurs jours."""
    unknown = set(slugs) - {cfg.slug for cfg in CATALOGUES}
    if not slugs or unknown:
        raise SystemExit("Préciser les marchands parmi " + ", ".join(c.slug for c in CATALOGUES))
    pending = {}
    for cfg, pages in CATALOGUES.items():
        if cfg.slug in slugs:
            if complete_snapshot(core.load_rows(cfg), pages, date.today()):
                print(f"{cfg.brand} · relevé déjà complet")
            else:
                pending[cfg] = pages
    return public_prices.run(pending)


def health(pauses=None) -> int:
    pauses = pauses or {}
    refused = dict(entry.split(":", 1) for entry in os.getenv("REFUSED", "").split())
    blocked = {cfg: refused[cfg.slug] for cfg in SITES
               if cfg in CATALOGUES and refused.get(cfg.slug) in ("403", "429")}
    ok, lines = core.health_report([cfg for cfg in SITES if cfg not in blocked and cfg.slug not in pauses])
    for cfg in SITES:
        if cfg.slug in pauses:
            lines.append(f"| {cfg.brand} | — | — | ⏸ Accès limité, prochain essai le {pauses[cfg.slug]} |")
    today = date.today()
    for cfg, code in blocked.items():
        rows = core.load_rows(cfg)
        for day in (today, today - timedelta(days=1)):
            if complete_snapshot(rows, CATALOGUES[cfg], day):
                lines.append(f"| {cfg.brand} | — | — | ⚠️ HTTP {code}, dernières fiches du {day} |")
                break
        else:
            lines.append(f"| {cfg.brand} | — | — | ❌ HTTP {code}, fiches incomplètes ou trop anciennes |")
            ok = False
    report = "\n".join(["### Relevés du jour", "", *lines, ""])
    print(report)
    # Résumé affiché en tête du run dans l'onglet Actions.
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(report + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["--recover"]:
        sys.exit(recover(sys.argv[2:]))
    if "--catalogues" in sys.argv:
        sys.exit(public_prices.run(CATALOGUES))
    if "--cloudflare" in sys.argv:
        core.DOCS_DIR = core.ROOT_DIR / "cloudflare-dist"
        core.PAGES_URL = "https://vrai-prix.atilago.workers.dev/"
        build_site()
        (core.DOCS_DIR / "_headers").write_text(
            "/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n"
            "/api/v1/prices.json\n  Cache-Control: public, max-age=300\n"
            '/api/v1/history.sqlite\n  Content-Disposition: attachment; filename="history.sqlite"\n',
            encoding="utf-8",
        )
        sys.exit(0)
    if "--health" in sys.argv:
        sys.exit(health())
    if "--excel" in sys.argv:
        for cfg in SITES:
            print(f"Excel : {core.export_excel(cfg)}")
    else:
        build_site()
