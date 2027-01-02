import pages from './pages.generated.mjs';
import {collect} from './collect.mjs';

export async function run(db,index,now) {
  const page = pages[index];
  if (!page) return {status:'unknown'};
  const day = new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Paris'}).format(now);
  const claim = await db.prepare(`INSERT OR IGNORE INTO vp_pilot(day,site,idx,status)
    SELECT ?,?,?,'started' WHERE NOT EXISTS
    (SELECT 1 FROM vp_pilot WHERE day=? AND site=? AND status!='ok')`)
    .bind(day,page.site,index,day,page.site).run();
  if (!claim.meta.changes) return {status:'skipped'};
  let result;
  try { result = await collect(page,day); } catch { result = {status:'network'}; }
  await db.prepare('UPDATE vp_pilot SET status=?, rows_json=? WHERE day=? AND idx=?')
    .bind(result.status,JSON.stringify(result.rows||[]),day,index).run();
  return {status:result.status,count:result.rows?.length||0};
}

export default {
  async fetch(request,env) {
    const path = new URL(request.url).pathname;
    const match = path.match(/^\/probe\/(\d{1,2})$/);
    if (!match || request.method!=='POST' || !env.PROBE || Date.now()>Number(env.EXPIRES)
        || request.headers.get('Authorization')!=='Bearer '+env.PROBE) return new Response(null,{status:404});
    return Response.json(await run(env.DB,Number(match[1]),new Date()));
  },
  async scheduled(event,env) {
    const now = new Date(event.scheduledTime);
    const hour = new Intl.DateTimeFormat('fr-FR',{timeZone:'Europe/Paris',hour:'2-digit',hourCycle:'h23'}).format(now);
    if (parseInt(hour,10)===12) await run(env.DB,now.getUTCMinutes()-2,now);
  }
};
