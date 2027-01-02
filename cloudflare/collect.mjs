// Seules les références du manifeste généré au déploiement sont acceptées.
function price(value) {
  if (!/^\d+(?:\.\d+)?$/.test(String(value)) || !(value > 0 && value < 10000)) throw Error('price');
  return Number(value);
}
function decode(s) {
  return JSON.parse(s.replace(/&quot;|&#34;/g,'"').replace(/&#039;|&apos;/g,"'").replace(/&amp;/g,'&'));
}
function nodes(html) {
  const result = [];
  for (const match of html.matchAll(/<script\b[^>]*ld\+json[^>]*>([\s\S]*?)<\/script>/gi)) {
    let doc;
    try { doc = JSON.parse(match[1]); } catch { continue; }
    for (const entry of [doc].flat()) result.push(...(entry?.['@graph'] || [entry]));
  }
  return result.filter(Boolean);
}
export function extract(page, html, day) {
  const {site,url,formats} = page;
  const found = new Map();
  function add(link, amount, available, size, limited=false) {
    const format = formats.find(f=>f.url===link && (!size || f.size===size));
    if (!format) return;
    if (typeof available!=='boolean' || found.has(format)) throw Error('ambiguous');
    found.set(format,{url:link,size:format.size,price:price(amount),stock:available,limited});
  }
  if (site==='nutripure'||site==='krc') {
    const p = decode(html.match(/id="product-details"\s+data-product="([^"]+)"/)[1]);
    const file = url.split('/').pop();
    if (String(p.id_product)!==file.split('-')[0]) throw Error('product');
    const active = p.availability==='available' && String(p.available_for_order)==='1';
    if (site==='krc') {
      const mode = html.match(/"is_catalog"\s*:\s*(true|false)/);
      if (!mode || !/"priceCurrency"\s*:\s*"EUR"/.test(html) ||
          String(p.id_product_attribute)!==file.split('-')[1] ||
          !html.includes('/img/cms/'+page.label)) throw Error('krc');
      const closed = mode[1]==='true'||/ukooOrderLimitCatalogModeAtLoad\s*=\s*true/.test(html);
      add(url,p.price_amount,active&&!closed,p.name.match(/\b(\d+)\s*KG\b/i)[1]+'kg',active);
    } else {
      if (!html.includes('property="product:price:currency" content="EUR"')) throw Error('currency');
      const label = p.attributes[file.includes('omega-3')?'4':'1'].name;
      const size = label.replace(/^Sachet /i,'').replace(/\s+(k?g)$/i,'$1').toLowerCase();
      add(url,p.price_amount,active,size);
    }
  } else {
    const products = nodes(html);
    for (const p of products) {
      if (site==='decathlon') {
        const group = '#ItemGroup-'+url.split('/').at(-2);
        if (!products.some(n=>n['@id']===group && n.brand?.name==='DECATHLON')
            || p.isVariantOf?.['@id']!==group || p.offers?.url!==url) continue;
      } else if (site==='bulk') {
        if (p.sku!=='BPB-CMON-0000-EU1') continue;
      } else if (site==='nutrimuscle'||site==='esn') {
        if (p['@type']!=='ProductGroup') continue;
      } else if (p.url!==url) continue;
      if (site==='protealpes' && url.endsWith('/creatine/')) {
        if (p.offers?.[0]?.priceCurrency!=='EUR') continue;
        const variants = decode(html.match(/<form\b[^>]*data-product_variations="([^"]+)"/)[1]);
        for (const v of variants) {
          if (!v.variation_is_active || !v.is_purchasable) continue;
          const [,n,u] = v.attributes.attribute_pa_poids.match(/^(\d+)-(kg|g)$/);
          add(url,v.display_price,v.is_in_stock,(Number(n)*(u==='kg'?1000:1))+'g');
        }
        continue;
      }
      for (const v of p.hasVariant || [p]) {
        for (const offer of [v.offers || []].flat()) {
          const spec = site==='decathlon' ? offer.priceSpecification :
            site==='protealpes' ? offer.priceSpecification?.[0] : offer;
          const link = site==='protealpes' ? url : offer.url;
          if (!formats.some(f=>f.url===link)) continue;
          if (spec?.priceCurrency!=='EUR' || (offer.priceValidUntil || '9999')<day ||
              (site==='decathlon' && spec.valueAddedTaxIncluded!==true)) throw Error('invalid');
          const stock = offer.availability?.split('/').pop();
          if (!['InStock','OutOfStock'].includes(stock)) throw Error('stock');
          add(link,spec.price,stock==='InStock');
        }
      }
    }
  }
  if (!found.size || found.size!==formats.length) throw Error('incomplete');
  return [...found.values()];
}

export async function collect(page, day, fetcher=fetch) {
  const r = await fetcher(page.url,{redirect:'manual',signal:AbortSignal.timeout(20000),
    headers:{'User-Agent':'VraiPrix/1.0','Accept':'text/html'}});
  if (r.status!==200) {
    await r.body?.cancel();
    return {status:'http-'+r.status};
  }
  if (!r.headers.get('Content-Type')?.includes('text/html') || Number(r.headers.get('Content-Length'))>8388608)
    return {status:'content'};
  const html = await r.text();
  if (html.length>8388608) return {status:'content'};
  try {return {status:'ok',rows:extract(page,html,day)};}
  catch {return {status:'unverified'};}
}
