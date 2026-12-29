"""Relevés HTTP des catalogues fixes. Une seule tentative par fiche et par exécution."""
import os
import subprocess
from time import sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import hsn_tracker as core


def fetch(url, use_curl):
    if use_curl:
        result = subprocess.run(
            ["curl", "--silent", "--max-time", "25", "--user-agent", "VraiPrix/1.0",
             "--write-out", "\n%{http_code}", url], check=True, stdout=subprocess.PIPE)
        body, _, status = result.stdout.rpartition(b"\n")
        if status != b"200":
            raise HTTPError(url, int(status), "Réponse inattendue", {}, None)
        return body.decode("utf-8")
    request = Request(url, headers={"User-Agent": "VraiPrix/1.0"})
    with urlopen(request, timeout=25) as response:
        return response.read().decode("utf-8")


def collect(cfg, pages):
    """Ne publier un nouveau relevé qu'après validation de toutes les fiches du site."""
    rows = []
    for index, (url, parse) in enumerate(pages.items()):
        if index:
            sleep(1)
        source = fetch(url, cfg.slug in {"decathlon", "nutripure"})
        found = list(parse(source))
        if not found:
            raise ValueError("Aucune offre exploitable")
        rows.extend(found)
    clean, ok, reason = core.sanity_check_rows(rows, cfg)
    if not ok or len(clean) != len(rows):
        raise ValueError(reason)
    core.append_rows(clean, cfg)
    return len(clean)


def run(catalogues):
    refused = []
    failed = False
    for cfg, pages in catalogues.items():
        try:
            count = collect(cfg, pages)
            print(f"{cfg.brand} · {count} formats")
        except HTTPError as error:
            error.close()
            print(f"{cfg.brand} · HTTP {error.code}, arrêt pour ce marchand")
            if error.code in (403, 429):
                refused.append(f"{cfg.slug}:{error.code}")
            else:
                failed = True
        except Exception as error:
            # Aucun corps de réponse, paramètre d’URL ou détail de session dans les logs.
            print(f"{cfg.brand} · échec du relevé ({type(error).__name__})")
            failed = True
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            print("refused=" + " ".join(refused), file=out)
    return 1 if failed else 3 if refused else 0
