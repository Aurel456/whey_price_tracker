"""Guides statiques et exemples de prix calculés depuis les observations communes."""
import re
from datetime import date
from html import escape
from statistics import median

import guide_creatine
import guide_market
import guide_omega
import guide_soy
import guide_tests
from guide_art import draw
import theme


GUIDES = {
    "soja-whey": ("Protéines", "Soja et whey, pourquoi un tel écart de prix ?",
                  "Deux sacs de 2 kg, neuf acides aminés indispensables et une différence de prix à expliquer.", "#dff7a0", guide_soy),
    "creatine": ("Créatine", "Que paies-tu dans un pot de créatine ?",
                 "Monohydrate, Creapure® et finesse de la poudre. On décortique un écart de prix de un à dix.", "#dcd5ff", guide_creatine),
    "omega-3": ("Oméga-3", "Que contient ta capsule de 1 000 mg ?",
                "Lis la portion, calcule le prix au gramme d’EPA et de DHA et vérifie l’oxydation de l’huile.", "#ffe0a2", guide_omega),
    "analyses": ("Qualité", "Métaux lourds, comment lire un rapport d’analyse ?",
                 "Du numéro de lot aux microgrammes par portion, retrouve les chiffres qui comptent.", "#aeeadd", guide_tests),
    "marche": ("Économie", "Le marché des compléments alimentaires",
               "France, Europe, monde. Qui achète ces produits et que mesurent les milliards annoncés ?", "#c9dbff", guide_market),
}


def cards(keys):
    return '<div class="read-grid">' + ''.join(
        f'<a class="read-card" href="guide-{key}.html"><div style="background:{color}">{draw(key)}</div>'
        f'<span>{tag} →</span><h3>{title}</h3><p>{lead}</p></a>'
        for key in keys for tag, title, lead, color, _ in [GUIDES[key]]
    ) + '</div>'


def teaser():
    return ('<section class="wrap reading"><h2>Les guides Vrai Prix</h2>'
            '<p>Du prix du sachet à la composition de la poudre.</p>'
            + cards(list(GUIDES)[:3]) +
            '<a class="more-guides" href="guides.html">Tous les guides, du marché aux analyses →</a></section>')


def price_box(rows, soy):
    if soy:
        slugs = ("isolat-de-proteine-de-soja-2-0", "evowhey-protein")
        names = ("Isolat de soja 2.0", "Evowhey Protein")
        size, column, unit = "2kg", "Prix/kg protéine (€)", "kg de protéines"
    else:
        slugs = ("creatine-monohydratee-en-poudre-200-mesh", "creatine-excell-100-creapure-en-poudre")
        names = ("Monohydrate 200 mesh", "Excell Creapure®")
        size, column, unit = "500g", "Coût/kg créatine (€)", "kg de poudre"
    days = {}
    for r in rows:
        slug = (r.get("URL") or "").rstrip("/").split("/")[-1]
        if (slug not in slugs or not r.get("En stock") or not r.get("Date")
                or (r.get(column) or 0) <= 0 or "".join((r.get("Taille") or "").lower().split()) != size):
            continue
        days.setdefault(r["Date"], {})[slug] = r[column]
    common = sorted(d for d, offers in days.items() if len(offers) == 2)
    if not common:
        return '<aside>Aucun relevé commun en stock pour ces deux formats.</aside>'
    latest = days[common[-1]]
    values = [latest[s] for s in slugs]
    ratio = median(days[d][slugs[1]] / days[d][slugs[0]] for d in common)
    def fmt(number):
        return f"{number:.2f}".replace(".", ",")
    bars = "".join(
        f'<div class="cost"><b>{name}</b><strong>{fmt(v)} €</strong></div>'
        f'<div class="track"><div style="width:{v/max(values)*100:.2f}%"></div></div>'
        for name, v in zip(names, values)
    )
    day = date.fromisoformat(common[-1]).strftime("%d/%m/%Y")
    return (f'<figure class="prices"><figcaption>HSN · Prix par {unit} · {day}</figcaption>{bars}'
            f'<p>Ce jour-là, le prix d’{names[1]} représente <b>{fmt(values[1]/values[0])} fois</b> '
            f'celui du premier produit. Sur les {len(common)} jours où les deux formats étaient en stock '
            f'avec un prix, le rapport médian est de {fmt(ratio)}.</p>'
            '<a href="dashboard.html">Explorer les relevés HSN →</a></figure>')


def creatine_market(core, sites):
    """Même jour et même poids, avec un lien par référence."""
    offers = []
    day = date.today().isoformat()
    for site in sites:
        for row in core.load_rows(site):
            if (row["Date"] == day and row["Type produit"] == "creatine"
                    and row["En stock"] and row["Prix (€)"] and core._parse_size_kg(row["Taille"]) == .5
                    and (row["URL"] or "").startswith("https://")):
                offers.append((row["Prix (€)"], site.brand, row["Produit"], row["URL"]))
    if len({offer[1] for offer in offers}) < 2:
        return ""
    bars = "".join(
        f'<div class="cost"><a href="{escape(url)}">{escape(brand)} · {escape(name)}</a>'
        f'<strong>{format(price, ".2f").replace(".", ",")} €</strong></div>'
        f'<div class="track"><div style="width:{price/max(offers)[0]*100:.2f}%"></div></div>'
        for price, brand, name, url in sorted(offers)
    )
    return (f'<figure class="prices"><figcaption>Créatine · Prix des sachets et pots de 500 g · '
            f'{date.today():%d/%m/%Y}</figcaption>{bars}<p>Formats en stock relevés le même jour, '
            'hors livraison. Chaque lien mène à la fiche du marchand.</p></figure>')


def generate(core, sites=()):
    out = core.DOCS_DIR
    out.mkdir(exist_ok=True, parents=True)
    rows = core.load_rows(core.HSN_CFG)

    def write(file, title, lead, body):
        head = (f'<!doctype html><html lang="fr"><head><meta charset="utf-8">'
                f'<meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>{escape(title)} · Vrai Prix</title>{core._share_meta(title,lead,file)}'
                f'<style>{core.RECO_CSS}{theme.CSS}{CSS}</style></head><body>{theme.NAV}')
        (out / file).write_text(head + '<main>' + body + '</main></body></html>', encoding="utf-8")

    title = "Les guides Vrai Prix"
    lead = "Comprendre le marché, comparer les compositions et vérifier les promesses des fabricants."
    write("guides.html", title, lead,
          f'<div class="wrap library"><h1>{title}</h1><p>{lead}</p>{cards(GUIDES)}</div>')
    for key, (tag, title, lead, color, module) in GUIDES.items():
        body = module.BODY
        if "<!--PRICES-->" in body:
            market = creatine_market(core, sites) if key == "creatine" else ""
            body = body.replace("<!--PRICES-->", price_box(rows, key == "soja-whey") + market)
        body = re.sub(r'\[(\d+)\]', r'<a class="ref" href="#source-\1">[\1]</a>', body)
        sources = ''.join(f'<li id="source-{i}"><a href="{escape(url)}">{escape(name)}</a></li>'
                          for i, (name, url) in enumerate(module.SOURCES, 1))
        related = [k for k in ("analyses", "soja-whey", "creatine", "omega-3", "marche") if k != key][:3]
        write(f"guide-{key}.html", title, lead, f"""
        <header class="intro" style="background:{color}"><div class="wrap">
        <div><a href="guides.html">← Les guides</a> &nbsp; / &nbsp; {tag}
        <h1>{title}</h1><p>{lead}</p></div>{draw(key)}</div></header>
        <article>{body}<h2>Sources et lectures</h2><ol>{sources}</ol>
        <a class="more-guides" href="index.html#compare">Comparer les offres →</a></article>
        <div class="wrap reading"><h2>À lire aussi</h2>{cards(related)}</div>""")
    print(f"Guides : {len(GUIDES)} articles et leur sommaire")


CSS = """
.intro .wrap{display:flex;align-items:center;justify-content:space-between;gap:3%;padding-block:42px}
.intro .drawing{width:26%;flex-shrink:0}.intro a{font-weight:bold;text-decoration:underline}
.library{padding-block:54px}.intro h1,.library h1{font-size:clamp(32px,4.2vw,56px);line-height:1.04;letter-spacing:-.045em;margin:15px 0}
.intro p,.library>p{font-size:18px;max-width:66ch}
article{max-width:764px;padding:12px 24px 48px;margin:auto;font-size:17px;line-height:1.72}
article h2{margin:38px 0 14px;letter-spacing:-.03em;line-height:1.18;font-size:29px}
article h3{margin:28px 0 10px}article p{margin:14px 0}
article ul,article ol{padding-left:24px}article li{margin:9px 0}article ol{font-size:15px}
article :target{background:#e4ffaf}article a{color:#2047b1;text-decoration:underline;text-underline-offset:3px}
.ref{font-size:.8em;font-weight:700;white-space:nowrap}article aside,details,.calc,.prices{background:white;border-radius:14px;padding:20px;margin:20px 0}
article aside{border-left:6px solid #7691f2}summary{cursor:pointer;font-weight:700}
.prices{background:#101c38;color:white;padding:25px}.prices a{color:#c6f855}
.prices p,.prices a{font-size:15px}.cost{display:flex;justify-content:space-between;gap:10px;margin-top:16px}
.cost strong{white-space:nowrap}.track{background:#344267;border-radius:6px;margin-top:5px}
.track div{height:13px;border-radius:6px;background:#c6f855}.track+.cost+.track div{background:#a5baff}
.calc{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.calc label{font-size:15px;font-weight:600}.calc input,.calc button{display:block;width:100%;border:1px solid #92a1bb;border-radius:8px;padding:10px;font:inherit;color:inherit}
.calc button{background:white;cursor:pointer;font-size:14px}.calc output{grid-column:1/-1;background:#dff7a0;padding:14px;font-weight:bold;border-radius:8px}
@media(max-width:620px){.intro .wrap{display:block;padding-block:22px;position:relative}.intro .drawing{position:absolute;right:9px;top:3px;width:63px}
.intro h1{margin-top:24px}.intro p{font-size:16px}article{padding:0 16px 30px;font-size:16px}article h2{font-size:24px}
.prices,.calc{padding:16px}.calc{grid-template-columns:1fr}}
"""
