"""Relevés des catalogues fixes. Un seul GET par fiche, toujours revalidé."""
from dataclasses import dataclass
from datetime import date
from email.parser import BytesHeaderParser
import gzip
from hashlib import sha256
from io import BytesIO
import json
import os
import re
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep
from urllib.error import HTTPError
from urllib.parse import parse_qsl, urlsplit
from urllib.request import Request, urlopen

import hsn_tracker as core
import worker_prices


CACHE_DIR = core.ROOT_DIR / ".cache" / "vraiprix"
MAX_BYTES = 8 * 1024 * 1024
MAX_CACHE = 512 * 1024
AGENT = "VraiPrix/1.0"


def _validators(headers):
    """Ne recopier dans une requête que les deux validateurs HTTP attendus."""
    result = {}
    tag = headers.get("ETag", "")
    modified = headers.get("Last-Modified", "")
    if re.fullmatch(r'(?:W/)?"[!#-~]{0,256}"', tag):
        result["If-None-Match"] = tag
    if re.fullmatch(r"[A-Za-z]{3}, \d{2} [A-Za-z]{3} \d{4} \d{2}:\d{2}:\d{2} GMT", modified):
        result["If-Modified-Since"] = modified
    return result


def _cacheable(headers):
    control = ",".join(headers.get_all("Cache-Control", [])).lower()
    vary = ",".join(headers.get_all("Vary", [])).lower()
    return not any(x in control for x in ("no-store", "private")) and not any(
        x in vary for x in ("*", "cookie", "authorization"))


def _safe_rows(url, rows):
    # Seuls les paramètres de sélection de format utilisés par les boutiques.
    return isinstance(rows, list) and bool(rows) and all(
        isinstance(r, dict) and r.get("name") and r.get("size")
        and isinstance(r.get("price"), (int, float)) and 0 < r["price"] < 100000
        and type(r.get("en_stock")) is bool
        and r["url"].split("?")[0].rstrip("/") == url.rstrip("/")
        and all(k in {"variant", "view", "o"} for k, _ in parse_qsl(urlsplit(r["url"]).query))
        for r in rows)


def _cached(path, url):
    try:
        if path.stat().st_size <= MAX_CACHE:
            entry = json.loads(path.read_bytes())
            if (entry["until"] >= date.today().isoformat()
                    and _validators(entry["headers"]) and _safe_rows(url, entry["rows"])):
                return entry
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return {}


def _save(path, entry):
    # Le cache est facultatif. Une écriture interrompue ne doit pas l’endommager.
    try:
        payload = json.dumps(entry, ensure_ascii=False, allow_nan=False).encode()
        if len(payload) > MAX_CACHE:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(payload)
        os.replace(tmp.name, path)
    except (OSError, ValueError, TypeError):
        pass


def _download(url, use_curl, conditional):
    headers = {"User-Agent": AGENT, "Accept-Encoding": "gzip", **conditional}
    if use_curl:
        args = ["curl", "--disable", "--silent", "--max-time", "25", "--max-filesize",
                str(MAX_BYTES), "--suppress-connect-headers", "--include"]
        for key, value in headers.items():
            args.extend(["--header", f"{key}: {value}"])
        result = subprocess.run(args + ["--write-out", "\n%{http_code}", url],
                                check=True, stdout=subprocess.PIPE)
        raw, _, code = result.stdout.rpartition(b"\n")
        status = int(code)
        if status not in (200, 304):
            raise HTTPError(url, status, "Réponse inattendue", {}, None)
        while True:
            head, sep, body = raw.partition(b"\r\n\r\n")
            if not sep or not head.startswith(b"HTTP/"):
                raise ValueError("En-têtes HTTP absents")
            if not head.split()[1].startswith(b"1"):
                return status, BytesHeaderParser().parsebytes(head.partition(b"\r\n")[2]), body
            raw = body  # réponse intermédiaire, par exemple HTTP 103
    try:
        with urlopen(Request(url, headers=headers), timeout=25) as response:
            return response.status, response.headers, response.read(MAX_BYTES + 1)
    except HTTPError as error:
        if error.code != 304:
            raise
        error.close()
        return 304, error.headers, b""


@dataclass
class Page:
    source: str
    path: Path
    metadata: dict


def fetch(url, use_curl):
    path = CACHE_DIR / (sha256(url.encode()).hexdigest() + ".json")
    cached = _cached(path, url)
    status, headers, body = _download(url, use_curl, _validators(cached.get("headers", {})))
    if status == 304 and not cached:
        raise ValueError("Réponse 304 sans offre validée")
    if status not in (200, 304):
        raise HTTPError(url, status, "Réponse inattendue", headers, None)
    if not _cacheable(headers) or status == 200:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
    if status == 304:
        return cached["rows"]
    if len(body) > MAX_BYTES:
        raise ValueError("Fiche trop volumineuse")
    if headers.get("Content-Encoding", "").lower() == "gzip":
        with gzip.GzipFile(fileobj=BytesIO(body)) as stream:
            body = stream.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError("Fiche décompressée trop volumineuse")
    source = body.decode("utf-8")
    if not _cacheable(headers) or not _validators(headers):
        return source
    # Une promotion expirée doit repasser dans le parseur, même à HTML identique.
    dates = re.findall(r'"priceValidUntil"\s*:\s*"(\d{4}-\d{2}-\d{2})', source)
    metadata = {"headers": {k: headers[k] for k in ("ETag", "Last-Modified") if k in headers and _validators({k: headers[k]})},
                "until": min(dates, default="9999-12-31")}
    return Page(source, path, metadata)


def collect(cfg, pages):
    """Ne publier un nouveau relevé qu'après validation de toutes les fiches du site."""
    rows, pending = [], []
    for index, (url, parse) in enumerate(pages.items()):
        if index:
            sleep(1)
        page = fetch(url, cfg.slug in {"decathlon", "nutripure"})
        if isinstance(page, list):  # HTTP 304 uniquement
            found = page
        elif isinstance(page, Page):
            found = list(parse(page.source))
            if _safe_rows(url, found):
                pending.append((page.path, dict(page.metadata, rows=found)))
        else:
            found = list(parse(page))
        if not found:
            raise ValueError("Aucune offre exploitable")
        rows.extend(found)
    clean, ok, reason = core.sanity_check_rows(rows, cfg)
    if not ok or len(clean) != len(rows):
        raise ValueError(reason)
    core.append_rows(clean, cfg)
    for path, entry in pending:
        _save(path, entry)
    return len(clean)


def run(catalogues):
    refused = []
    failed = False
    for cfg, pages in catalogues.items():
        try:
            count = worker_prices.import_site(cfg, pages)
            if count is None:
                count = collect(cfg, pages)
                print(f"{cfg.brand} · {count} formats · Python")
            else:
                print(f"{cfg.brand} · {count} formats · Cloudflare")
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
