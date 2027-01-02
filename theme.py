"""Identité commune aux pages statiques, utilisable hors ligne."""

from base64 import b64encode
from pathlib import Path
import json
from guide_art import draw

ASSETS = Path(__file__).parent / "design"


def asset(file):
    return (ASSETS / file).read_text(encoding="utf-8")


HEART = '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M12 21L3 12C-3 5 7 -1 12 6C17 -1 27 5 21 12Z"/></svg>'
NAV = f"""<nav class="vp-nav" aria-label="Navigation principale"><div class="wrap">
<a class="vp-logo" href="index.html" aria-label="Vrai Prix, accueil">
<svg viewBox="0 0 44 44" width="43" height="43" aria-hidden="true"><g transform="rotate(-13 22 22)" stroke="#191a16" stroke-width="2.6">
<circle cx="22" cy="22" r="20" fill="#cbfa48"/><path d="M11 24Q22 40 33 24" fill="none" stroke-linecap="round"/>
<path d="M17 13V18M27 13V18" stroke-linecap="round" stroke-width="4"/></g></svg>VRAI<span>PRIX</span></a>
<div class="vp-links"><a href="index.html#compare">Comparateur</a><a href="guides.html">Guides</a>
<a href="index.html#sites">Marchands</a><a href="index.html#data">Données</a></div>
<a class="vp-fav" href="index.html#favoris">{HEART}<span>Mes favoris</span></a></div></nav>"""

ART = asset("mascot.svg")
CSS = """
:root{--ink:#101c38;--muted:#516078;--bg:#f3f5fa;--whey:#244cc4;--lime:#c6f855}
body{background:var(--bg);color:var(--ink);font-variant-numeric:tabular-nums}
.wrap{max-width:1160px;margin:auto;padding:0 24px}
.vp-nav,.hero{background:var(--ink);color:white}
.vp-nav .wrap{display:flex;align-items:center;gap:26px;min-height:68px;border-bottom:1px solid #ffffff29}
.vp-nav a{color:white;text-decoration:none;font-size:14px;font-weight:600}
.vp-nav a:hover,.hero em{color:var(--lime)}
.vp-nav .vp-logo{display:flex;align-items:center;margin-right:auto;font:bold italic 22px Arial;letter-spacing:-1px}
.vp-logo i{width:26px;height:20px;transform:skew(-22deg);border:solid var(--lime);border-width:0 11px 0 6px;margin-right:10px}
.hero{padding:40px 0}.hero:after{display:none}.hero .wrap{position:relative}
.hero h1{font-size:clamp(34px,4.7vw,62px);line-height:1.04;letter-spacing:-.05em;max-width:68%}
.hero em{font-style:normal}.hero .lead{font-size:16px;color:#dbe4ff;max-width:min(63%,610px)}
.eyebrow{border:0;border-radius:0;background:none;color:var(--lime);padding:0;margin-bottom:12px}
.vp-art{position:absolute;right:2%;top:0;width:31%;height:100%}
.stats{gap:26px;margin-top:24px}.stat{padding:0;border:0;background:none}.stat b{font-size:20px}
section{padding:34px 0}.sec-head{margin-bottom:18px}
.vp-filters{display:flex;flex-wrap:wrap;gap:7px;margin:0 0 20px}
.vp-filters button,.vp-filters select{border:1px solid #ccd4e3;background:white;color:var(--ink);border-radius:8px;font:600 14px system-ui;padding:11px 16px;cursor:pointer}
.vp-filters button[aria-pressed=true]{color:white;background:var(--ink);border-color:var(--ink)}
.vp-filters select{margin-left:auto}.vp-filters button:hover{border-color:var(--ink)}
.vs-block{padding:0;background:none;border:0}.vs-card,.site-card,.edu-card,.reco{border-radius:14px;background:white}
.vs-card{border:1px solid #d5dce9;padding:22px;overflow-wrap:anywhere}
.vs-card-win{border:2px solid #101c38;padding:21px;box-shadow:0 4px 0 #101c38}
.vs-win{background:var(--lime);color:var(--ink);font-size:12px}.vs-lose{color:#485674}
.vs-metric{font-size:33px;color:var(--ink)}.vs-head .kind{display:none}
.vs-link{color:#2149bb}.vs-crit,.vs-ecart{font-size:14px}
.vp-data{background:var(--ink);color:white}.vp-data a{display:inline-block;background:var(--lime);padding:10px 16px;margin:14px 8px 0 0;color:var(--ink);border-radius:8px;font-weight:700}
body.dashboard{padding:0 3vw 32px}.dashboard .vp-nav{margin:0 -3vw 24px}
.dashboard .topnav a{border-radius:8px;color:var(--ink)}.dashboard h1{font-size:clamp(22px,3vw,34px);letter-spacing:-.04em}
.dashboard .type-tabs{overflow:auto}.dashboard .type-tabs button{flex-shrink:0}
.dashboard .card{border-radius:12px}.dashboard .sub{color:var(--muted)}
@media(max-width:740px){
.wrap{padding:0 16px}.vp-nav .wrap{gap:12px;min-height:57px}.vp-nav a{font-size:12px}
.vp-nav .vp-logo{font-size:16px;white-space:nowrap}.vp-logo i{display:none}
.hero{padding:26px 0}.hero h1,.hero .lead{max-width:100%}.vp-art{display:none}
.hero .lead{font-size:14px}.stats{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.vp-filters select{width:100%;margin:0}.vp-filters button{flex:1;padding:10px 5px;font-size:13px}
.vs-grid,.site-grid,.edu-grid,.pick-grid{grid-template-columns:minmax(0,1fr)}
.vs-block,.reco{padding:12px}.vs-block{padding:0}.sec-head h2{font-size:23px}
}
@media(max-width:385px){.vp-nav .wrap{gap:9px;padding:0 9px}.vp-nav a{font-size:11px}}
"""

CSS += """
.reading{padding-block:38px}.reading h2{letter-spacing:-.03em;font-size:27px}
.read-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px;margin-top:24px}
.read-card{border:1px solid #d5dce9;border-radius:16px;overflow:hidden;background:white;padding-bottom:22px}
.read-card:hover{border-color:var(--ink)}.read-card:hover svg{transform:rotate(-4deg)}
.read-card>div{display:grid;place-items:center;padding:12px}.read-card svg{width:176px;max-width:90%}
.read-card span,.read-card h3,.read-card p{display:block;margin:10px 20px 0}
.read-card span{margin-top:19px;text-transform:uppercase;letter-spacing:.08em;font-size:12px;font-weight:800;color:#284aac}
.read-card h3{line-height:1.2;font-size:21px;letter-spacing:-.025em}.read-card p{font-size:15px;color:var(--muted)}
.more-guides{display:inline-block;margin-top:22px;font-weight:700;color:#244cc4}
@media(max-width:850px){.read-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:620px){.read-grid{grid-template-columns:1fr}.vp-nav .wrap{flex-wrap:wrap;column-gap:13px;row-gap:5px;padding-block:12px}
.vp-nav a[href="index.html#sites"]{display:none}.read-card svg{width:145px}}
"""

# Les pages peuvent être ouvertes individuellement, même hors connexion.
for file, family, weight in (("anton", "Anton", "400"), ("dm", "DM", "100 1000")):
    font = b64encode((ASSETS / f"{file}.woff2").read_bytes()).decode()
    CSS += (f"/* {asset(file + '.LICENSE')} */\n"
            f"@font-face{{font-family:{family};font-weight:{weight};font-display:swap;"
            f"src:url(data:font/woff2;base64,{font}) format('woff2')}}\n")
CSS += asset("app.css")


def hero(day, sites, products, days, observations):
    return f"""<header class="splash"><div class="wrap">
    <div class="pitch"><div class="stamp"><i></i> Comparateur indépendant</div>
    <h1>Tes compléments<br><em>au vrai prix.</em></h1>
    <p>Compare la whey, la créatine et les oméga-3 selon la quantité d’actifs que tu achètes.</p>
    <div class="jump"><a class="action" href="#compare">Comparer les prix <span>↓</span></a>
    <a class="learn" href="guides.html">Lire les guides →</a></div></div>{ART}</div></header>
    <div class="tape"><div class="wrap"><span><i></i> Dernier relevé le {day}</span>
    <b>✳</b><span>{sites} marchands</span><b>✳</b><span>{products} produits classés</span>
    <b>✳</b><span>{days} jours d’historique</span><b>✳</b>
    <span>{observations:,} relevés de prix</span></div></div>""".replace(f"{observations:,}", f"{observations:,}".replace(",", " "))


def compare(snaps, kinds, match_html, today_str):
    offers = []
    for snap in snaps:
        for item in snap["items"]:
            kind = item["type"]
            if kind not in kinds or (kind == "whey" and item["categorie"] != "Whey"):
                continue
            metric = item[kinds[kind]["metric"]]
            if not metric or metric <= 0 or not item["prix"] or not item["url"].startswith("https://"):
                continue
            key = item["url"], item["taille"], item["produit"]
            offers.append(dict(kind=kind, limited=item["limited"], brand=snap["cfg"].brand, ranges=item["ranges"],
                               name=item["produit"], size=item["taille"], price=item["prix"],
                               native="native" in item["wheyTypes"], protein=item["prot"], epa=item["epa"], dha=item["dha"],
                               cost=metric, date=item["date"], url=item["url"],
                               history=snap["recent"].get(key, []), lows=snap["lows"].get(key, {})))
    latest = max(s["dates"][-1] for s in snaps)
    missing = [s["cfg"].brand for s in snaps if s["expired"]]
    coverage = ("<p class='fine'>Historique uniquement · "
                + ", ".join(missing) + ". <a href='#sites'>Consulter les historiques</a></p>") if missing else ""
    krc_note = ""
    if any(s["cfg"].slug == "krc" for s in snaps):
        krc_note = ('<p class="fine krc-note"><b>KRC Nutrition · Vente limitée</b> '
                    '<span id="krc-clock"></span> Les commandes ouvrent à midi, heure de Paris, '
                    'jusqu’à la limite quotidienne. Vérifie la disponibilité avant achat. '
                    '<a href="https://www.krc-nutrition.com/" target="_blank" rel="noopener">Vérifier chez KRC ↗</a>'
                    ' · <a href="krc-dashboard.html">Historique des prix</a></p>')
    data = json.dumps(offers, ensure_ascii=False).replace("<", r"\u003c")
    buttons = "".join(
        f'<button type="button" data-category="{key}" aria-pressed="false">{draw(art)}{name}'
        f'<span>{sum(o["kind"] == key for o in offers)}</span></button>'
        for key, name, art in [("whey", "Protéines", "soja-whey"), ("creatine", "Créatine", "creatine"),
                               ("omega3", "Oméga-3", "omega-3")]
    )
    ranges = [("", "Toutes", "Toutes les protéines"), ("native", "Native", "Whey native"),
              ("cfm", "CFM", "Isolat CFM"), ("basique", "Classique", "Gamme classique"),
              ("vegan", "Végétale", "Protéines végétales"), ("autre", "Autres", "Autres protéines")]
    range_buttons = "".join(
        f'<button type="button" data-range="{key}" aria-label="{label}" aria-pressed="false">'
        f'{draw(key or "soja-whey")}<span>{short}</span></button>'
        for key, short, label in ranges
        if not key or any(o["kind"] == "whey" and key in o["ranges"] for o in offers)
    )
    return f"""<section id="compare" data-snapshot="{latest}"><div class="wrap">
    <div class="compare-title"><h2>Le comparateur<span>.</span></h2>
    <label class="lookup"><svg viewBox="0 0 24 24" width="21" aria-hidden="true" stroke="currentColor" stroke-width="2" fill="none"><circle cx="10" cy="10" r="7"/><path d="M15 15L22 22"/></svg>
    <input id="find-offer" type="search" aria-label="Rechercher dans la catégorie" placeholder="Rechercher un produit…"></label></div>
    <p class="how">Dernière collecte le <b>{today_str}</b>. KRC Nutrition, Raptor Nutrition et AM Nutrition sont relevés le lundi. Les teneurs HSN proviennent de la fiche produit et peuvent varier selon le parfum. Les prix restent visibles 7 jours, puis passent dans l’historique. <b id="freshness"></b></p>{coverage}
    <div class="switches">{buttons}</div>
    <div id="tier" role="group" aria-label="Gamme de protéines">{range_buttons}</div>
    <div class="controls">
    <select id="vendor" aria-label="Marchand"></select>
    <label class="today-only"><input type="checkbox" id="today-only"> Prix du jour uniquement</label>
    <div class="unit" role="group" aria-label="Coût affiché"><button id="whole"></button><button id="portion"></button></div></div>
    <div class="stockbar"><div class="availability"><strong id="amount" role="status"></strong>
    <progress id="progress" aria-label="Formats affichés" max="1" value="0"></progress></div>
    <div class="period" role="group" aria-label="Classer par prix">
    <button data-window="0" aria-pressed="true">Dernier prix</button>
    <button data-window="90" aria-pressed="false">Min. 90 j</button>
    <button data-window="180" aria-pressed="false">Min. 180 j</button></div></div>
    <p id="period-note" class="fine"></p>
    <div id="results"></div><div class="after-list"><button id="more">Voir plus</button></div>
    <p class="fine" id="basis"></p>{krc_note}
    <details class="quick"><summary>Meilleur format par marchand</summary>{match_html}</details>
    <aside id="picks"><h3>Le top protéines selon tes priorités</h3>
    <div class="pick-grid"><article><span>01 · Budget</span><h4>Isolat de soja</h4>
    <p>Un bon choix pour réduire le coût par portion. Le mélange peut être épais. Ajoute l’eau avant la poudre, puis ajuste la quantité.</p>
    <div id="soy-pick"></div></article>
    <article><span>02 · Texture et tolérance</span><h4>Isolat de whey native</h4>
    <p>À essayer si tu préfères un shaker fluide. Un isolat est souvent pauvre en lactose. La mention « native » seule ne garantit ni la miscibilité ni une digestion facile.</p>
    <div id="native-pick"></div></article></div>
    <a href="guide-soja-whey.html">Soja ou whey, que dit la composition ? →</a></aside>
    <dialog id="saved"><div class="saved-top"><h2>Mes favoris</h2><button aria-label="Fermer">×</button></div>
    <p id="save-info"></p><div id="my-list"></div></dialog>
    <template id="heart-icon">{HEART}</template>
    <script id="catalogue" type="application/json">{data}</script>
    <script>{asset("compare.js")}</script></div></section>"""
