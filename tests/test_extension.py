"""Test local de la bulle sur une fiche MyProtein simulée, sans accès réseau."""
from pathlib import Path
import shutil

import pytest
from playwright.sync_api import expect, sync_playwright


def test_same_portions_different_weight():
    with sync_playwright() as pw:
        chromium = shutil.which("chromium") or pw.chromium.executable_path
        if not Path(chromium).exists():
            pytest.skip("Chromium absent")
        browser = pw.chromium.launch(executable_path=chromium)
        page = browser.new_page()
        page.route("**/*", lambda route: route.fulfill(content_type="text/html", body="""
            <button data-e2e="product_add-to-basket" data-sku="a"></button>
            <script type="application/ld+json">
            {"hasVariant":[
              {"sku":"a","name":"30 portions 750g","offers":{"price":24}},
              {"sku":"b","name":"30 portions 750g","offers":{"price":24.01}}
            ]}
            </script>"""))
        page.goto("https://fr.myprotein.com/test")
        page.evaluate("""() => {
          window.browser = {
            storage: {onChanged: {addListener() {}}, local: {get: async () => ({}), set: async () => {}}},
            runtime: {sendMessage: async () => ({
              product: {key:'test', type:'whey', ranked:true, nutri:{prot:80},
                sizes:[{size:'30 portions (1kg)', price:24, metric:30, inStock:true, rank:1, of:2}]},
              metric:{decimals:2}, best:[{key:'other', metric:30}],
              ranking:[[30,'other','1kg'],[30,'test','30 portions (1kg)']]
            })}
          };
        }""")
        page.add_script_tag(path=Path(__file__).parents[1] / "extension/content.js")
        expect(page.locator(".live .big")).to_have_text("40,00 €")
        expect(page.locator(".rankline")).to_contain_text("sur 2")
        expect(page.locator(".alt.win")).to_be_visible()
        page.locator("button[data-sku]").evaluate("el => el.dataset.sku = 'b'")
        expect(page.locator(".live .note")).to_contain_text("0,01 € de plus")
        browser.close()
