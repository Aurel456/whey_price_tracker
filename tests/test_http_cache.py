"""Revalidation des deux transports, sans contacter de marchand."""
import gzip
from email.message import Message
from io import BytesIO
from subprocess import CompletedProcess
from urllib.error import HTTPError

import pytest

import hsn_tracker as core
import merchants_tracker as merchant
import public_prices as prices

URL = "https://example.org/item"
MODIFIED = "Tue, 29 Dec 2026 10:00:00 GMT"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    monkeypatch.setattr(prices, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)


def offer(source):
    return [dict(name="Créatine", price=20, type_produit="creatine",
                 size="500g", url=URL + "?variant=12", en_stock=True)]


def headers(**extra):
    result = Message()
    for k, v in {"ETag": 'W/"abc"', "Last-Modified": MODIFIED, "Set-Cookie": "secret", **extra}.items():
        result[k] = v
    return result


@pytest.mark.parametrize("curl", [True, False])
def test_conditional_and_gzip(monkeypatch, curl):
    calls = []
    body = gzip.compress(b"<html>not cached</html>")
    h = headers(**{"Content-Encoding": "gzip"})

    def fake_curl(args, **kwargs):
        calls.append(" ".join(args).lower())
        raw = (b"HTTP/2 200 OK\r\n" + str(h).replace("\n", "\r\n").encode() + body + b"\n200"
               if len(calls) == 1 else b"HTTP/2 304 Not Modified\r\n\r\n\n304")
        return CompletedProcess(args, 0, stdout=raw)

    def fake_open(req, timeout):
        calls.append(" ".join(f"{k}: {v}" for k, v in req.header_items()).lower())
        if len(calls) > 1:
            raise HTTPError(URL, 304, "Not modified", Message(), None)
        response = BytesIO(body)
        response.status, response.headers = 200, h
        return response

    monkeypatch.setattr(prices.subprocess, "run", fake_curl)
    monkeypatch.setattr(prices, "urlopen", fake_open)
    from dataclasses import replace
    cfg = replace(merchant.NM, slug="decathlon" if curl else "nutrimuscle")
    parsed = []
    for _ in range(2):
        prices.collect(cfg, {URL: lambda text: parsed.append(text) or offer(text)})
    assert parsed == ["<html>not cached</html>"]
    assert len(calls) == 2 and "accept-encoding: gzip" in calls[0]
    assert "if-none-match" not in calls[0]
    assert 'if-none-match: w/"abc"' in calls[1]
    assert "if-modified-since: " + MODIFIED.lower() in calls[1]
    cache, = prices.CACHE_DIR.iterdir()
    assert "not cached" not in cache.read_text() and "secret" not in cache.read_text()
    assert len(core.load_rows(cfg)) == 1


@pytest.mark.parametrize("code", [403, 429])
def test_never_reuse_on_refusal(monkeypatch, code):
    monkeypatch.setattr(prices, "_download", lambda *_: (200, headers(), b"ok"))
    prices.collect(merchant.NM, {URL: offer})
    merchant.NM.prices_path.unlink()
    monkeypatch.setattr(prices, "_download", lambda *_: (code, headers(), b"denied"))
    assert prices.run({merchant.NM: {URL: offer}}) == 3
    assert not merchant.NM.prices_path.exists()


@pytest.mark.parametrize("control", ["private, max-age=3", "no-store"])
def test_cache_policy_purges_old_entries(monkeypatch, control):
    pages = iter([(200, headers(), b"ok"), (200, headers(**{"Cache-Control": control}), b"updated"),
                  (304, Message(), b"")])
    monkeypatch.setattr(prices, "_download", lambda *_: next(pages))
    prices.collect(merchant.NM, {URL: offer})
    prices.collect(merchant.NM, {URL: offer})
    assert not list(prices.CACHE_DIR.iterdir())
    with pytest.raises(ValueError, match="304"):
        prices.collect(merchant.NM, {URL: offer})


def test_expired_promo_forces_full_get(monkeypatch):
    calls = []

    def download(url, curl, validators):
        calls.append(validators)
        return 200, headers(), b'{"priceValidUntil":"2000-01-01"}'

    monkeypatch.setattr(prices, "_download", download)
    for _ in range(2):
        prices.collect(merchant.NM, {URL: offer})
    assert calls == [{}, {}]


def test_bounded_gzip_and_invalid_parse(monkeypatch):
    monkeypatch.setattr(prices, "MAX_BYTES", 128)
    h = headers(**{"Content-Encoding": "gzip"})
    monkeypatch.setattr(prices, "_download", lambda *_: (200, h, gzip.compress(b"x" * 4096)))
    with pytest.raises(ValueError, match="volumineuse"):
        prices.collect(merchant.NM, {URL: offer})
    monkeypatch.setattr(prices, "_download", lambda *_: (200, headers(), b"ok"))
    with pytest.raises(ValueError, match="offre"):
        prices.collect(merchant.NM, {URL: lambda _: []})
    assert not prices.CACHE_DIR.exists()
