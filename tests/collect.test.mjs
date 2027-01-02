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

import {slot,run} from '../cloudflare/slot.mjs';
test('Un seul créneau par jour, y compris au changement d’heure',()=>{
  for (const [date,hour] of [['2027-01-02',11],['2027-03-28',10],['2027-10-31',11]]) {
    for(const utc of [10,11]) assert.equal(slot(Date.parse(date+'T'+utc+':03:00Z')),utc===hour?3:-1);
  }
});
test('Une réservation refusée ne déclenche aucun GET',async()=>{
  const db={prepare(){return {bind(){return {run:async()=>({meta:{changes:0}})}}}}};
  let calls=0;
  const result=await run(db,[page],0,new Date(),()=>{calls++});
  assert.equal(result.status,'skipped');
  assert.equal(calls,0);
});
test('Les fiches hebdomadaires ne réservent un créneau que le lundi',async()=>{
  for (const monday of ['2027-01-04T11:00:00Z','2027-07-05T10:00:00Z']) {
    let claims=0;
    const db={prepare(){claims++;return {bind(){return {run:async()=>({meta:{changes:0}})}}}}};
    for(let i=0;i<7;i++){
      await run(db,[{...page,weekly:true}],0,new Date(Date.parse(monday)+i*86400000));
      assert.equal(claims,1);
    }
  }
});
