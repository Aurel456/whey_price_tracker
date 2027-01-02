import pages from './pages.generated.mjs';
import {slot,run} from './slot.mjs';

export default {
  async scheduled(event,env) {
    const index = slot(event.scheduledTime);
    if (index < 0) return;
    if (index===14) {
      await env.DB.prepare("DELETE FROM vp_collection WHERE day < date('now','-14 days')").run();
      return;
    }
    if (!pages[index]) return;
    const result = await run(env.DB,pages,index,new Date(event.scheduledTime));
    console.log(pages[index].site,index,result.status,result.count);
    if (!['ok','skipped'].includes(result.status)) throw Error('Collecte incomplète');
  }
};
