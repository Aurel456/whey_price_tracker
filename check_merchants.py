"""Diagnostic en lecture seule des quatre catalogues ayant renvoyé un refus HTTP."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.error import HTTPError

import decathlon_tracker
import merchants_tracker
import nutripure_tracker
import protealpes_am
import public_prices as prices


def check(cfg, pages):
    rows = []
    for index, (url, parse) in enumerate(pages.items()):
        if index:
            sleep(1)
        page = prices.fetch(url, cfg.slug in {"decathlon", "nutripure"})
        offers = list(parse(page.source if isinstance(page, prices.Page) else page))
        if not offers or not prices._safe_rows(url, offers):
            raise ValueError("offres invalides")
        rows.extend(offers)
    clean, ok, reason = prices.core.sanity_check_rows(rows, cfg)
    if not ok or len(clean) != len(rows):
        raise ValueError(reason)
    return len(clean)


def main():
    errors = 0
    catalogues = {**nutripure_tracker.catalogues(), **decathlon_tracker.catalogues(),
                  merchants_tracker.NM: merchants_tracker.catalogues()[merchants_tracker.NM],
                  protealpes_am.PA: protealpes_am.catalogues()[protealpes_am.PA]}
    original = prices.CACHE_DIR
    with TemporaryDirectory() as tmp:
        try:
            prices.CACHE_DIR = Path(tmp)
            for cfg, pages in catalogues.items():
                try:
                    count = check(cfg, pages)
                except HTTPError as exc:
                    print(f"{cfg.slug} · HTTP {exc.code} · arrêt pour ce marchand")
                    errors += 1
                except Exception as exc:
                    print(f"{cfg.slug} · {type(exc).__name__} · catalogue incomplet")
                    errors += 1
                else:
                    print(f"{cfg.slug} · {len(pages)} fiches · {count} prix")
        finally:
            prices.CACHE_DIR = original
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
