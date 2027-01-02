import pages from './pages.generated.mjs';
import {run} from './slot.mjs';

export default {
  async fetch(request,env) {
    const path = new URL(request.url).pathname;
    const match = path.match(/^\/probe\/(\d{1,2})$/);
    if (!match || request.method!=='POST' || !env.PROBE || Date.now()>Number(env.EXPIRES)
        || request.headers.get('Authorization')!=='Bearer '+env.PROBE) return new Response(null,{status:404});
    return Response.json(await run(env.DB,pages,Number(match[1]),new Date(),fetch,true));
  }
};
