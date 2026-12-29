"""Contrôles hors ligne des téléchargements et de l'arrêt sur refus."""
import asyncio
from collections import Counter
from pathlib import Path
import shutil
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from playwright.async_api import async_playwright

import hsn_tracker as core
import myprotein_tracker as mp


@pytest.mark.parametrize("status", [403, 429])
def test_stop_on_first_refusal(status):
    async def check():
        for fn, args in (
            (core.get_product_urls, (["cat", "other"],)),
            (core.scrape_product, ("p",)),
            (mp.scrape_product, ("p", "whey")),
        ):
            page = SimpleNamespace(url="about:blank", goto=AsyncMock(return_value=SimpleNamespace(status=status)))
            with pytest.raises(core.MerchantRefused, match=str(status)):
                await fn(page, *args)
            page.goto.assert_awaited_once()

    asyncio.run(check())


def test_chromium_reuses_scripts_without_images():
    """Le serveur sur loopback laisse fonctionner le cache natif de Chromium."""
    hits = Counter()

    async def serve(reader, writer):
        try:
            request = await reader.readuntil(b"\r\n\r\n")
            path = request.split()[1].decode("ascii")
            hits[path] += 1
            if path == "/shared.js":
                mime, body = "application/javascript", b"window.loaded = true;"
            else:
                mime = "text/html"
                body = (b'<title>Produit</title><script src="/shared.js"></script>'
                        b'<img src="/product.webp?v=2"><img src="/icon.png">')
            writer.write(f"HTTP/1.1 200 OK\r\nContent-Type: {mime}\r\nContent-Length: {len(body)}\r\n"
                         "Cache-Control: public, max-age=120\r\nConnection: close\r\n\r\n".encode() + body)
            await writer.drain()
        except asyncio.IncompleteReadError:
            pass
        finally:
            writer.close()

    async def check():
        server = await asyncio.start_server(serve, "127.0.0.1", 0)
        async with server, async_playwright() as pw:
            chromium = shutil.which("chromium")
            if not chromium and not Path(pw.chromium.executable_path).exists():
                pytest.skip("Chromium absent")
            browser = await pw.chromium.launch(executable_path=chromium)
            page = await core.catalogue_page(browser)
            for path in ("a", "b"):
                await core.visit(page, f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/{path}", 5000)
                await page.wait_for_load_state("load")
                assert await page.evaluate("window.loaded === true")
            await browser.close()

    asyncio.run(check())
    assert hits["/a"] == hits["/b"] == hits["/shared.js"] == 1
    assert not hits["/product.webp?v=2"] and not hits["/icon.png"]
