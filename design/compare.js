(() => {
  const byId = id => document.getElementById(id);
  const offers = JSON.parse(byId('catalogue').textContent);
  const buttons = [...document.querySelectorAll('[data-category]')];
  const tier = byId('tier'), vendor = byId('vendor'), find = byId('find-offer');
  const dialog = byId('saved'), favoriteLink = document.querySelector('.vp-fav');
  const ranges = [...tier.querySelectorAll('[data-range]')];
  let selected = '';
  const units = {
    whey: ['Par kg', 'Pour 30 g', 'de protéines', .03, 2],
    creatine: ['Par kg', 'Pour 5 g', 'de poudre', .005, 2],
    omega3: ['Par g', 'Pour 500 mg', 'd’EPA + DHA', .5, 3]
  };
  const clean = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const esc = s => String(s).replaceAll('&', '&amp;').replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;').replaceAll('"', '&quot;');
  const euro = (n, d=2) => n.toLocaleString('fr-FR', {style:'currency', currency:'EUR',
    minimumFractionDigits:d, maximumFractionDigits:d});
  const day = iso => iso.split('-').reverse().join('/');
  const todayOnly = byId('today-only');
  const parisDate = new Intl.DateTimeFormat('sv-SE', {timeZone:'Europe/Paris',
    year:'numeric', month:'2-digit', day:'2-digit'});
  let today = parisDate.format(new Date());
  const age = o => (Date.parse(today) - Date.parse(o.date)) / 86400000;
  const recent = o => age(o)>=0 && age(o)<=7;
  const visible = o => recent(o) && (!todayOnly.checked || o.date===today);
  function freshness(o) {
    const days = age(o);
    const label = !days ? 'Aujourd’hui' : days<=3 ? 'Il y a '+days+' j · stock à vérifier'
      : 'Il y a '+days+' j · prix et stock à vérifier';
    return '<span class="age '+(!days?'fresh':days<=3?'late':'old')+'">'+label+'</span>';
  }
  const id = o => o.url + '|' + o.size;
  const key = 'vp.favoris.v1';
  let saved = new Set(), persistent = true;
  try { saved = new Set(JSON.parse(localStorage.getItem(key) || '[]')); }
  catch { persistent = false; }
  let period = 0;
  const windows = [...document.querySelectorAll('[data-window]')];
  const priceAt = o => period ? o.lows[period] : o;
  let kind, portion = false, limit = 5;
  const heart = byId('heart-icon').innerHTML;
  const limitedBadge = o => o.limited ? ' <span class="limited">Vente limitée · 12 h</span>' : '';
  const paris = new Intl.DateTimeFormat('fr-FR', {timeZone:'Europe/Paris', hour:'2-digit', minute:'2-digit', hourCycle:'h23'});
  function updateOpening(now = new Date()) {
    const clock = byId('krc-clock');
    if (!clock) return;
    const hour = Number(paris.format(now).slice(0,2));
    // À midi UTC le décalage parisien est déjà celui de l’ouverture, même le dimanche du changement d’heure.
    const noonUTC = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()+(now.getUTCHours()>=12 || hour>=12 ? 1 : 0), 12);
    const offset = Number(paris.format(noonUTC).slice(0,2))-12;
    const mins = Math.ceil((noonUTC - offset*3600000 - now.getTime()) / 60000);
    clock.textContent = hour===12 ? 'Créneau habituel en cours. ' :
      'Prochaine ouverture dans '+Math.floor(mins/60)+' h '+String(mins%60).padStart(2,'0')+' min. ';
    for (const link of document.querySelectorAll('.limited-shop')) {
      link.textContent = hour===12 ? 'Vérifier ↗' : 'À 12 h ↗';
    }
  }
  if (byId('krc-clock')) setInterval(()=>updateOpening(), 30000);
  function saveButton(o) {
    const active = saved.has(id(o));
    return `<button class="like" data-save="${offers.indexOf(o)}" aria-pressed="${active}"
      aria-label="${active ? 'Retirer des favoris' : 'Ajouter aux favoris'} · ${esc(o.name)} ${esc(o.size)}">${heart}</button>`;
  }
  function history(o) {
    const points = o.history.slice().sort(([a],[b]) => a.localeCompare(b));
    if (points.length < 2) return '<span class="new">Historique court</span>';
    const values = points.map(p => p[1]), low = Math.min(...values), high = Math.max(...values);
    const start = Date.parse(points[0][0]), duration = Date.parse(points.at(-1)[0]) - start;
    const plot = points.map(([date,p],i) => {
      const x = 2 + 96 * (Date.parse(date)-start)/(duration || 1);
      const y = high===low ? 15 : 27 - 24 * (p-low)/(high-low);
      return (i===0 ? 'M' : 'H') + x.toFixed(2) + (i===0?' ':'V') + y.toFixed(2);
    }).join('');
    return `<details class="trend"><summary aria-label="Historique du prix du format"><svg viewBox="0 0 100 30" aria-hidden="true">
      <path d="${plot}" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"/></svg>30 j</summary>
      <div>Prix du format sur 30 jours<br>Min. ${euro(low)} · Max. ${euro(high)}<br>${points.length} relevés</div></details>`;
  }
  function composition(o) {
    if (o.kind==='whey' && o.protein) return ' · '+o.protein.toLocaleString('fr-FR')+' g de protéines / 100 g';
    if (o.kind==='omega3' && (o.epa || o.dha)) return ' · '+((o.epa||0)+(o.dha||0))+' mg EPA + DHA / capsule';
    return '';
  }
  function render() {
    const pool = offers.filter(visible);
    for (const btn of ranges) {
      btn.setAttribute('aria-pressed', btn.dataset.range===selected);
    }
    const delayed = pool.some(o=>o.date!==today);
    windows.find(btn=>btn.dataset.window==='0').textContent = delayed ? 'Dernier prix' : 'Prix du jour';
    byId('freshness').textContent = delayed ? 'Les stocks des relevés précédents sont à vérifier.' : '';
    for (const btn of buttons) {
      btn.querySelector('span').textContent = pool.filter(o=>o.kind===btn.dataset.category).length;
    }
    picks();
    const [base, dose, label, factor, digits] = units[kind];
    const query = clean(find.value.trim());
    const eligible = o => o.kind===kind && (kind!=='whey' || !selected || o.ranges.includes(selected));
    for (const opt of vendor.options) {
      opt.hidden = !!opt.value && !pool.some(o => eligible(o) && o.brand===opt.value);
    }
    if (vendor.selectedOptions[0]?.hidden) vendor.value = "";
    const filtered = pool.filter(o => eligible(o)
      && (!vendor.value || vendor.value===o.brand) && clean([o.name,o.brand,o.size].join(' ')).includes(query))
      .filter(o=>priceAt(o))
      .sort((a,b) => priceAt(a).cost-priceAt(b).cost || a.cost-b.cost || a.price-b.price);
    for (const btn of windows) btn.setAttribute('aria-pressed', Number(btn.dataset.window)===period);
    const older = filtered.filter(o=>o.date!==today).length;
    byId('period-note').textContent = period
      ? 'Tri par minimum sur '+period+' jours, hors ruptures. Le nombre de relevés varie selon le format. Le minimum passé peut ne plus être disponible.'
      : 'Tri par coût unitaire '+(older ? 'au dernier relevé de chaque marchand' : 'du jour')+'. Le prix du format figure sous son nom.';
    document.querySelector('.quick').hidden = todayOnly.checked || offers.some(o=>!recent(o)) || !!period || (kind==='whey' && !selected);
    const krcNote = document.querySelector('.krc-note');
    if (krcNote) krcNote.hidden = kind==='omega3' || !!(vendor.value && vendor.value!=='KRC Nutrition');
    byId('picks').hidden = kind!=='whey';
    byId('whole').textContent = base;
    byId('portion').textContent = dose;
    byId('whole').setAttribute('aria-pressed',!portion);
    byId('portion').setAttribute('aria-pressed',portion);
    const unit = (portion ? dose : base) + ' ' + label;
    const rows = filtered.slice(0,limit).map((o,i) => `
      <div class="offer">
        <span class="place">${String(i+1).padStart(2,'0')}</span>
        <div class="product"><b>${esc(o.brand)}</b>${limitedBadge(o)}${freshness(o)}<a href="${esc(o.url)}" target="_blank" rel="noopener">${esc(o.name)}</a>
        <small>${esc(o.size)} · ${euro(o.price)} · ${day(o.date)}${composition(o)}</small></div>
        ${history(o)}
        <div class="truecost"><strong>${euro(priceAt(o).cost*(portion?factor:1), digits)}</strong><small>${unit}</small>
        ${period ? '<small class="low">Min. du '+day(priceAt(o).date)+' · '+priceAt(o).days+' relevé'+(priceAt(o).days>1?'s':'')+'</small><small>'+(o.date===today?'Jour':'Dernier prix')+' · '+euro(o.cost*(portion?factor:1),digits)+'</small>' : ''}</div>
        ${saveButton(o)}
        <a class="shop${o.limited?" limited-shop":""}" href="${esc(o.url)}" target="_blank" rel="noopener" aria-label="Voir chez ${esc(o.brand)}">Voir <span>→</span></a>
      </div>`).join('');
    byId('results').innerHTML = rows || (offers.some(recent)
      ? '<p class="empty">Aucune offre pour ces filtres. <button id="clear">Réinitialiser</button></p>'
      : '<p class="empty">Aucun format comparable au dernier relevé. <a href="#sites">Consulter les historiques</a></p>');
    if (query) {
      // Proposer les autres familles sans mélanger leurs classements.
      for (const block of blocks) {
        const {kind:group, tier:grade, label:groupLabel} = block.dataset;
        if (group===kind && (kind!=='whey'||!selected||grade===selected)) continue;
        if (!pool.some(o=>o.kind===group && (!grade || o.ranges.includes(grade))
            && clean(o.name+' '+o.size).includes(query))) continue;
        const jump = document.createElement('button');
        jump.className='found';
        jump.textContent='Voir aussi · '+groupLabel+' →';
        jump.onclick = () => {
          const term=find.value;
          if (grade) selected=grade;
          selectCategory(group);
          find.value=term;
          render();
        };
        byId('results').append(jump);
      }
    }
    byId('progress').max = filtered.length || 1;
    byId('progress').value = Math.min(limit,filtered.length);
    const limited = filtered.filter(o=>o.limited && o.date===today).length;
    const stock = filtered.length - older - limited;
    const parts = [stock && stock+' en stock', limited && limited+' en vente limitée',
      older && older+' à vérifier'].filter(Boolean);
    byId('progress').hidden = !filtered.length;
    byId('amount').textContent = !filtered.length ? 'Aucun format' :
      Math.min(limit,filtered.length)+' / '+filtered.length+
      (older || limited ? ' · '+parts.join(' · ') :
        filtered.length===1?' format en stock':' formats en stock');
    updateOpening();
    byId('more').hidden = filtered.length <= 5;
    byId('more').dataset.fold = limit>=filtered.length?'yes':'no';
    byId('more').textContent = limit>=filtered.length?'Réduire ↑':'Voir plus ↓';
    byId('basis').textContent = 'Tri par coût croissant, hors livraison. '+(portion?'Quantité de comparaison, sans recommandation de prise. ':'')+
      (filtered.some(o=>o.history.length>1)?'Touche une courbe pour voir les prix du format.':'');
    document.querySelectorAll('.vs-block').forEach(el => {
      el.hidden = el.dataset.kind!==kind || (kind==='whey' && el.dataset.tier!==selected);
    });
  }
  function selectCategory(next) {

    kind = next;
    for (const b of buttons) b.setAttribute('aria-pressed', b.dataset.category===kind);
    tier.hidden = kind!=='whey';
    find.value = ''; vendor.value = ''; limit=5;
    render();
  }
  function favorites() {
    const chosen = offers.filter(o=>recent(o) && saved.has(id(o)));
    favoriteLink.querySelector('span').textContent = 'Mes favoris'+(chosen.length?' ('+chosen.length+')':'');
    byId('save-info').textContent = persistent ? 'Enregistrés sur cet appareil. Les ruptures sont masquées.' : 'Disponibles pendant cette visite.';
    byId('my-list').innerHTML = chosen.map(o=>`<div class="pick"><div><b>${esc(o.brand)}</b>${limitedBadge(o)}${freshness(o)}
      <a href="${esc(o.url)}" target="_blank" rel="noopener">${esc(o.name)}</a>
      <small>${esc(o.size)} · ${euro(o.price)} · ${day(o.date)}${composition(o)}</small></div>${saveButton(o)}</div>`).join('')
      || '<p class="empty">Touche le cœur à côté d’une offre pour la retrouver ici.</p>';
  }
  const blocks = [...document.querySelectorAll('.vs-block')];
  for (const btn of ranges) {
    btn.onclick = () => {
      selected = btn.dataset.range;
      limit = 5;
      render();
    };
  }
  for (const btn of windows) btn.onclick = () => {
    period = Number(btn.dataset.window);
    limit = 5;
    render();
  };
  function pick(id, matches) {
    const best = offers.filter(o=>visible(o) && o.kind==='whey' && matches(clean(o.name), o)).sort((a,b)=>a.cost-b.cost)[0];
    byId(id).innerHTML = best
      ? '<a href="'+esc(best.url)+'" target="_blank" rel="noopener">'+esc(best.brand)+limitedBadge(best)+freshness(best)+' · '+esc(best.name)+' · '+esc(best.size)+' ↗</a><strong>'+euro(best.cost*.03)+' / 30 g de protéines</strong><small>Meilleur coût pour ce type au relevé · '+day(best.date)+'</small>'
      : 'Aucun format correspondant en stock au dernier relevé.';
  }
  function picks() {
    pick('soy-pick', name=>name.includes('soja') && name.includes('isolat'));
    pick('native-pick', (name,o)=>o.native && name.includes('isolat') && name.includes('whey'));
  }
  todayOnly.onchange = () => {limit=5;render();};
  vendor.add(new Option('Tous les marchands',''));
  for (const name of new Set(offers.map(o=>o.brand))) vendor.add(new Option(name,name));
  for (const b of buttons) {
    b.hidden = !blocks.some(x=>x.dataset.kind===b.dataset.category);
    b.onclick = ()=>selectCategory(b.dataset.category);
  }
  vendor.onchange = find.oninput = () => {limit=5;render();};
  byId('whole').onclick = () => {portion=false;render();};
  byId('portion').onclick = () => {portion=true;render();};
  byId('more').onclick = e => {const fold=e.currentTarget.dataset.fold==='yes';
    limit=fold?5:limit+10;render();
    if(fold) byId('compare').scrollIntoView();};
  document.addEventListener('click', e=>{
    if (e.target.id==='clear') {selected=''; todayOnly.checked=false; period=0; selectCategory(kind);}
    const btn = e.target.closest('[data-save]');
    if (!btn) return;
    const token = id(offers[btn.dataset.save]);
    if (saved.has(token)) saved.delete(token); else saved.add(token);
    try { localStorage.setItem(key,JSON.stringify([...saved])); }
    catch {persistent=false;}
    favorites();
    const row = byId('results').querySelector('[data-save="'+btn.dataset.save+'"]');
    if (row) row.setAttribute('aria-pressed',saved.has(token));
    if (row) row.setAttribute('aria-label',(saved.has(token)?'Retirer des favoris':'Ajouter aux favoris')+' · '+offers[btn.dataset.save].name+' '+offers[btn.dataset.save].size);
  });
  favoriteLink.onclick = e=>{e.preventDefault();dialog.showModal();};
  dialog.querySelector('button').onclick = ()=>dialog.close();
  dialog.onclick = e=>{if(e.target===dialog)dialog.close();};
  if(location.hash==='#favoris') dialog.showModal();
  function refreshDate() {
    const next = parisDate.format(new Date());
    if (today !== next) { today = next; favorites(); render(); }
  }
  setInterval(refreshDate, 60000);
  document.addEventListener('visibilitychange', refreshDate);
  favorites();
  selectCategory(blocks[0]?.dataset.kind || 'whey');
})();
