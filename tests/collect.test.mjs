import {test} from 'node:test';
import assert from 'node:assert/strict';
import {collect,extract} from '../cloudflare/collect.mjs';

const url='https://example.org/a';
const link=url+'?variant=123';
const page={site:'esn',url,formats:[{url:link,size:'500g'}]};
const day='2027-01-02';
function sample(overrides={}) {
  const offers={url:link,priceCurrency:'EUR',price:15,availability:'https://schema.org/InStock',...overrides};
  const item={'@type':'ProductGroup',hasVariant:[{offers}]};
  return '<script type="application/ld+json">'+JSON.stringify(item)+'</script>';
}
test('Offre identifiée par sa variante, stock contrôlé',()=>{
  assert.equal(extract(page,sample(),day)[0].price,15);
  assert.equal(extract(page,sample({availability:'OutOfStock'}),day)[0].stock,false);
  for(const invalid of [{url},{priceCurrency:'USD'},{price:0},{availability:'Unknown'},{priceValidUntil:'2026-12-30'}])
    assert.throws(()=>extract(page,sample(invalid),day));
});
test('Un refus ou une redirection arrête la collecte',async()=>{
  for(const status of [301,403,429]){
    let count=0;
    const r=await collect(page,day,async (target,options)=>{
      assert.equal(target,url);
      assert.equal(options.redirect,'manual');
      count++;
      return new Response('',{status});
    });
    assert.equal(r.status,'http-'+status);
    assert.equal(count,1);
  }
});
