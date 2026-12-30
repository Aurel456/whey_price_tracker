import {test} from 'node:test';
import assert from 'node:assert/strict';
import worker from '../cloudflare/worker.mjs';

const env = {
  DB: {prepare(){throw new Error('D1 unavailable')}},
  ASSETS: {fetch(){return new Response('{"version":1}')}}
};

test('Le catalogue statique reste lisible en cas de panne D1', async () => {
  const response = await worker.fetch(new Request('https://example.test/api/v1/prices.json'), env);
  assert.equal(response.headers.get('X-VraiPrix-Source'), 'static');
  assert.equal((await response.json()).version, 1);
});

test('Une panne ne produit pas un historique inventé', async () => {
  const response = await worker.fetch(new Request('https://example.test/api/v1/history?site=hsn&date=2026-12-28'), env);
  assert.equal(response.status, 503);
});
