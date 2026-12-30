// API publique en lecture seule. Aucune URL marchande n'est acceptée.
export default {
  async fetch(request, env) {
    if (!['GET', 'HEAD'].includes(request.method)) {
      return new Response(null, {status: 405, headers: {Allow: 'GET, HEAD'}});
    }
    const {pathname, searchParams} = new URL(request.url);
    let site, day;
    if (pathname === '/api/v1/prices.json') {
      site = '_api';
      day = 'current';
    } else if (pathname === '/api/v1/history') {
      site = searchParams.get('site');
      day = searchParams.get('date');
      const ms = Date.parse(day);
      if (!site || !/^[a-z][a-z0-9-]{0,40}$/.test(site) ||
          !/^\d{4}-\d{2}-\d{2}$/.test(day) || !Number.isFinite(ms) ||
          new Date(ms).toISOString().slice(0,10) !== day) {
        return Response.json({error:'Paramètres site et date (AAAA-MM-JJ) requis'}, {status:400});
      }
    } else {
      return env.ASSETS ? env.ASSETS.fetch(request) : new Response(null, {status:404});
    }
    let doc;
    try {
      doc = await env.DB.prepare('SELECT etag, body FROM vp_documents WHERE site=? AND day=?')
        .bind(site, day).first();
      if (!doc && site !== '_api') return new Response(null, {status:404});
    } catch {
      console.error('D1 indisponible');
    }
    if (!doc) {
      if (site === '_api' && env.ASSETS) {
        const asset = await env.ASSETS.fetch(request);
        const fallback = new Response(asset.body, asset);
        fallback.headers.set('X-VraiPrix-Source', 'static');
        return fallback;
      }
      return new Response(null, {status:503, headers:{'Retry-After':'60'}});
    }
    const etag = '"'+doc.etag+'"';
    const headers = {'X-VraiPrix-Source':'d1', 'Content-Type':'application/json; charset=utf-8', ETag:etag,
      'Cache-Control':'public, max-age=300', 'X-Content-Type-Options':'nosniff'};
    if (request.headers.get('If-None-Match')?.split(',').some(t => ['*', etag, 'W/'+etag].includes(t.trim()))) {
      return new Response(null, {status:304, headers});
    }
    return new Response(request.method === 'HEAD' ? null : doc.body, {headers});
  }
};
