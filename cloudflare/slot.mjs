import {collect} from './collect.mjs';

export async function run(db,pages,index,now,fetcher=fetch,pilot=false) {
  const table = pilot ? 'vp_pilot' : 'vp_collection';
  const page = pages[index];
  if (!page) return {status:'unknown'};
  // À midi à Paris, la date UTC est la même, été comme hiver.
  if (page.weekly && now.getUTCDay() !== 1) return {status:'skipped'};
  const day = new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Paris'}).format(now);
  const claim = await db.prepare(`INSERT OR IGNORE INTO ${table}(day,site,idx,status)
    SELECT ?,?,?,'started' WHERE NOT EXISTS
    (SELECT 1 FROM ${table} WHERE day=? AND site=? AND status!='ok')`)
    .bind(day,page.site,index,day,page.site).run();
  if (!claim.meta.changes) return {status:'skipped'};
  let result;
  try { result = await collect(page,day,fetcher); } catch { result = {status:'network'}; }
  await db.prepare(`UPDATE ${table} SET status=?, rows_json=? WHERE day=? AND idx=?`)
    .bind(result.status,JSON.stringify(result.rows||[]),day,index).run();
  return {status:result.status,count:result.rows?.length||0};
}

export function slot(timestamp) {
  const now = new Date(timestamp);
  const hour = new Intl.DateTimeFormat('fr-FR',{timeZone:'Europe/Paris',hour:'2-digit',hourCycle:'h23'}).format(now);
  return parseInt(hour,10)===12 ? now.getUTCMinutes() : -1;
}
