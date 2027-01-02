"""
HSN Whey Price Tracker
======================
Lance ce script pour ajouter les prix du jour dans data/hsn_prices.csv et
régénérer le dashboard + la page reco HSN dans docs/.

Usage: python hsn_tracker.py      (scrape HSN)
       python build.py            (régénère toutes les pages depuis data/)

Dépendances: pip install -r requirements.txt
             python -m playwright install chromium
"""

import asyncio
import csv
import json
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout

import theme
import guides

# ── Configuration ─────────────────────────────────────────────────────────────
ROOT_DIR         = Path(__file__).parent
DATA_DIR         = ROOT_DIR / "data"
DOCS_DIR         = ROOT_DIR / "docs"
DESCRIPTIONS_PATH = Path(__file__).parent / "descriptions.json"
TAGS_PATH        = Path(__file__).parent / "tags.json"
ERROR_LOG_PATH   = Path(__file__).parent / "errors.log"


# ── Config multi-sites ────────────────────────────────────────────────────────
# Toute la couche stockage + dashboard + recommandations + sanity est partagée entre
# les sites scrapés (HSN, MyProtein, …). Le seul paramètre qui change est l'ensemble
# des chemins/noms de fichiers en sortie + l'étiquette de marque. On les regroupe
# dans un SiteConfig passé en paramètre optionnel (défaut = HSN → comportement
# historique inchangé). Un nouveau site = un nouveau SiteConfig, sans dupliquer le
# dashboard.
@dataclass(frozen=True)
class SiteConfig:
    name: str               # identifiant interne ("HSN", "MyProtein")
    brand: str              # libellé affiché dans les titres/H1 du dashboard
    site_domain: str        # domaine affiché sur la page reco ("hsnstore.fr")
    slug: str               # préfixe des fichiers data/ ("hsn" → data/hsn_prices.csv)
    error_log_path: Path    # journal d'erreurs
    # Toutes les pages générées vivent dans docs/ (servi par GitHub Pages, et
    # ouvrable en local tel quel : les liens entre pages sont relatifs).
    dashboard_docs: str     # dashboard technique
    reco_docs: str          # page recommandations du site
    # Lien croisé vers le dashboard de l'AUTRE site (nav inter-sites sur la page
    # centrale). Laisser brand vide pour ne pas afficher de lien.
    other_brand: str = ""
    other_dashboard_docs: str = ""

    @property
    def prices_path(self) -> Path:
        """Historique des prix : une ligne par (jour, produit, taille)."""
        return DATA_DIR / f"{self.slug}_prices.csv"

    @property
    def products_path(self) -> Path:
        """Fiches produit (ingrédients, profil AA…) : une ligne par URL."""
        return DATA_DIR / f"{self.slug}_products.csv"


HSN_CFG = SiteConfig(
    name="HSN",
    brand="HSN",
    site_domain="HSNstore.fr",
    slug="hsn",
    error_log_path=ERROR_LOG_PATH,
    dashboard_docs="dashboard.html",
    # L'accueil (index.html) est le comparatif multi-sites, la page reco HSN est
    # un cran plus loin.
    reco_docs="hsn.html",
    other_brand="MyProtein",
    other_dashboard_docs="myprotein-dashboard.html",
)

# URL publique du site (GitHub Pages) — pour les aperçus de lien (Open Graph).
PAGES_URL = "https://aurel456.github.io/whey_price_tracker/"


def _share_meta(title: str, description: str, page: str) -> str:
    """Balises description + Open Graph : sans elles, un lien collé dans
    WhatsApp/Discord/Reddit s'affiche sans titre ni résumé."""
    t, d = _esc(title), _esc(description)
    url = PAGES_URL + ("" if page == "index.html" else page)
    return (
        f"<meta name='description' content='{d}'>\n"
        "<meta property='og:type' content='website'>\n"
        "<meta property='og:locale' content='fr_FR'>\n"
        f"<meta property='og:title' content='{t}'>\n"
        f"<meta property='og:description' content='{d}'>\n"
        f"<meta property='og:url' content='{url}'>\n"
        "<meta name='twitter:card' content='summary'>\n"
    )


# Sanity checks : bornes large pour détecter UNIQUEMENT les erreurs de parsing
# (cellule vide → 0, mauvaise unité × 1000, valeurs négatives, etc.).
# La catégorie réelle (Whey ≥70% / Aliments enrichis 30-70% / Autres <30%) est
# gérée par _detect_category — ce check ne doit PAS filtrer par catégorie.
PROT_MIN_PCT = 5.0
PROT_MAX_PCT = 95.0

CATEGORY_URLS = [
    "https://www.hsnstore.fr/nutrition-sportive/proteines/whey",
    "https://www.hsnstore.fr/nutrition-sportive/proteines/whey?p=2",
    "https://www.hsnstore.fr/nutrition-sportive/proteines",
]

# URLs supplémentaires à toujours inclure (même si non listées en catégorie)
EXTRA_URLS = [
    "https://www.hsnstore.fr/marques/sport-series/evobasic-whey",
    "https://www.hsnstore.fr/marques/sport-series/evolate-2-0-sans-edulcorants-whey-isolate-cfm",
    "https://www.hsnstore.fr/marques/raw-series/isolat-de-proteine-de-lait",
    "https://www.hsnstore.fr/marques/sport-series/evowhey-protein-sans-edulcorants",
    "https://www.hsnstore.fr/marques/raw-series/isolat-de-proteine-hydrolysee-de-clear-whey",
    "https://www.hsnstore.fr/marques/raw-series/100-isolat-de-proteine-de-lactoserum-hydrolyse",
    "https://www.hsnstore.fr/marques/sport-series/evolate-2-0-whey-isolate-cfm",
    "https://www.hsnstore.fr/marques/raw-series/100-whey-protein-isolate",
]

# Oméga-3 (capsules, métriques différentes : €/g EPA+DHA)
OMEGA3_URLS = [
    "https://www.hsnstore.fr/marques/essential-series/premium-omega-3-tg-ifos-1000mg",
    "https://www.hsnstore.fr/marques/essential-series/omega-3-huile-de-poisson-1000mg",
    "https://www.hsnstore.fr/marques/essential-series/ultra-omega-3-tg-ifos-1000mg",
]

# Créatine (poudre, métrique : €/kg de poudre de créatine)
CREATINE_URLS = [
    "https://www.hsnstore.fr/marques/raw-series/creatine-excell-100-creapure-en-poudre",
    "https://www.hsnstore.fr/marques/raw-series/creatine-monohydratee-en-poudre-200-mesh",
    "https://www.hsnstore.fr/marques/raw-series/monohydrate-de-creatine-ultra-fin-en-poudre-500-mesh",
]

PAGE_TIMEOUT = 30_000
CLICK_WAIT   = 700
# Les ressources communes restent en cache dans le contexte du marchand.
# Ne pas utiliser context.route(), qui désactive le cache HTTP de Chromium.
SKIP_EXTENSIONS = ("avif", "gif", "ico", "jpeg", "jpg", "png", "webp", "svg",
                   "woff", "woff2", "ttf", "otf", "mp3", "mp4", "webm", "mov")

PORT_RE = re.compile(
    r'(?:DDM:\s*([\d/]+)\s*\|)?\s*PORT\.:\s*(\d+)'
    r'(?:\s*\|\s*COÛT/PORT\.:\s*([\d,\s\xa0]+€))?'
    r'(?:\s*\|\s*PX/KG:\s*([\d,\s\xa0]+€))?'
)

# ── Logging d'erreurs ─────────────────────────────────────────────────────────
def log_error(url: str, reason: str, cfg: "SiteConfig" = None) -> None:
    """Append une ligne dans errors.log avec timestamp + url + raison."""
    log_path = (cfg or HSN_CFG).error_log_path
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with log_path.open("a", encoding="utf-8") as f:
        f.write(f"[{ts}] {url}\n   {reason}\n")


# ── Schéma des données ────────────────────────────────────────────────────────
HEADERS    = [
    "Date", "Produit", "URL", "Taille", "Prix (€)",
    "Portions", "Coût/portion (€)", "Prix/kg (€)", "DDM",
    "Description courte", "Mots-clés",
    # Colonnes nutrition / coût protéine
    "Prix/kg protéine (€)", "Coût/30g protéine (€)",
    "Protéines (g/100g)", "Énergie (kcal/100g)",
    "Glucides (g/100g)", "Lipides (g/100g)", "Sel (g/100g)",
    "Leucine (mg/100g)", "Isoleucine (mg/100g)", "Valine (mg/100g)",
    "Ingrédients", "Profil AA (JSON)",
    # Score qualitatif : seuil anabolique = 3g leucine
    "Coût/3g leucine (€)",
    # Catégorie : Whey / Aliments enrichis / Autres (déduite du % de protéine)
    "Catégorie",
    # Type de produit : whey / omega3 / creatine (déduit de l'URL)
    "Type produit",
    # Champs spécifiques omega-3 et créatine (vides pour les whey)
    "EPA (mg/dose)", "DHA (mg/dose)", "Coût/g EPA+DHA (€)",
    "Créatine (g/dose)", "Coût/kg créatine (€)",
    # Disponibilité (False si rupture de stock détectée au scraping)
    "En stock",
]
COL_WIDTHS = [12, 45, 50, 12, 12, 10, 18, 15, 12, 60, 50,
              18, 18, 16, 18, 16, 16, 14, 16, 16, 14, 80, 60,
              18, 18,
              14, 14, 14, 18, 14, 18,
              10]


# Colonnes lourdes et quasi constantes pour une URL donnée : elles vivent dans
# data/<slug>_products.csv (une ligne par URL, réécrit à chaque run) au lieu
# d'être recopiées chaque jour dans l'historique. Sans ça le CSV HSN pesait 12 Mo
# après 6 mois (dont 70 % d'ingrédients répétés), contre 3,6 Mo une fois séparé.
PRODUCT_COLS = ["Description courte", "Mots-clés", "Ingrédients", "Profil AA (JSON)"]
PRICE_COLS = [h for h in HEADERS if h not in PRODUCT_COLS]
NUMERIC_COLS = {
    h for h in HEADERS
    if h == "Portions" or any(u in h for u in ("(€)", "(g/", "(mg/", "(kcal/"))
}
BOOL_COLS = {"En stock", "Vente limitée"}


# ── Stockage CSV ──────────────────────────────────────────────────────────────
# CSV texte plutôt qu'Excel : un .xlsx est un zip, git doit stocker le fichier
# entier à chaque commit quotidien (le dépôt grossissait d'~1 Mo/jour). Un CSV
# auquel on ajoute des lignes se compresse en delta quasi gratuit, se lit dans
# n'importe quel outil et se diffe. `export_excel()` reste dispo pour consulter
# l'historique dans Excel.
def _fmt_cell(val) -> str:
    if val is None:
        return ""
    if isinstance(val, bool):
        return "True" if val else "False"
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val)


def _cast_cell(col: str, raw: str):
    """Inverse de `_fmt_cell` : reproduit les types que renvoyait openpyxl
    (None si vide, int si entier, float sinon, bool pour `En stock`)."""
    if raw is None or raw == "":
        return None
    if col in BOOL_COLS:
        return raw == "True"
    if col in NUMERIC_COLS:
        try:
            return float(raw) if any(c in raw for c in ".eE") else int(raw)
        except ValueError:
            return None
    return raw


def _clean(val):
    if val is None:
        return None
    return str(val).replace("\xa0", " ").replace(",", ".").replace("€", "").strip()


def _to_float(val):
    c = _clean(val)
    if not c:
        return None
    try:
        return float(c)
    except ValueError:
        return None


def _row_record(r: dict, today: str) -> dict:
    """Ligne scrapée (clés internes) → dict keyé par les en-têtes HEADERS.
    L'ordre de `data` doit rester le miroir de HEADERS / COL_WIDTHS."""
    aa = r.get("amino_acids") or {}
    data = [
        today, r.get("name", ""), r.get("url", ""), r.get("size", ""),
        _to_float(r.get("price")),
        _to_float(r.get("portions")) if r.get("portions") else None,
        _to_float(r.get("cout_portion")),
        _to_float(r.get("px_kg")),
        r.get("ddm", ""),
        r.get("desc_short", ""),
        r.get("keywords", ""),
        # Coût protéine + nutrition
        r.get("px_kg_proteine"),
        r.get("cout_30g_proteine"),
        r.get("proteines_100g"),
        r.get("energie_kcal_100g"),
        r.get("glucides_100g"),
        r.get("lipides_100g"),
        r.get("sel_100g"),
        aa.get("L-Leucine") or aa.get("Leucine"),
        aa.get("L-Isoleucine") or aa.get("Isoleucine"),
        aa.get("L-Valine") or aa.get("Valine"),
        r.get("ingredients", ""),
        json.dumps(aa, ensure_ascii=False) if aa else "",
        r.get("cout_3g_leucine"),
        r.get("categorie", ""),
        r.get("type_produit", "whey"),
        r.get("epa_mg_dose"),
        r.get("dha_mg_dose"),
        r.get("cout_g_epa_dha"),
        r.get("creatine_g_dose"),
        r.get("cout_kg_creatine"),
        r.get("en_stock", True),
    ]
    return dict(zip(HEADERS, data))


def _read_csv(path: Path) -> list:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _load_products(cfg: "SiteConfig") -> dict:
    """{url: {col: valeur}} pour les colonnes PRODUCT_COLS."""
    return {
        rec["URL"]: {c: _cast_cell(c, rec.get(c, "")) for c in PRODUCT_COLS}
        for rec in _read_csv(cfg.products_path)
    }


HSN_FISH_OIL = "https://www.hsnstore.fr/marques/essential-series/omega-3-huile-de-poisson-1000mg"


def _omega_per_capsule(url, epa, dha):
    # Cette référence affiche les teneurs pour deux capsules.
    if (url or "").rstrip("/") == HSN_FISH_OIL and (epa, dha) == (360, 240):
        return 180, 120
    return epa, dha


def price_rows(cfg):
    """Harmonise les unités sans réécrire les archives brutes."""
    for rec in _read_csv(cfg.prices_path):
        row = {h: _cast_cell(h, rec.get(h, "")) for h in PRICE_COLS}
        if cfg.slug == "krc":
            row["Vente limitée"] = rec.get("Vente limitée") == "True"
        epa, dha = row["EPA (mg/dose)"], row["DHA (mg/dose)"]
        corrected = _omega_per_capsule(row["URL"], epa, dha)
        if corrected != (epa, dha):
            row["EPA (mg/dose)"], row["DHA (mg/dose)"] = corrected
            caps = _parse_size_caps(row["Taille"])
            price = row["Prix (€)"]
            row["Coût/g EPA+DHA (€)"] = round(price / (caps * sum(corrected) / 1000), 3) if price and caps else None
        yield row


def load_rows(cfg: "SiteConfig" = HSN_CFG) -> list:
    """Tout l'historique d'un site, une dict par ligne keyée par HEADERS — même
    forme que l'ancienne lecture Excel. Les colonnes produit sont rejointes
    depuis le fichier produits par URL."""
    products = _load_products(cfg)
    rows = []
    for row in price_rows(cfg):
        row.update(products.get(row.get("URL") or "", dict.fromkeys(PRODUCT_COLS)))
        rows.append({h: row[h] for h in HEADERS} | ({"Vente limitée": row["Vente limitée"]} if "Vente limitée" in row else {}))
    return rows


def append_rows(rows: list, cfg: "SiteConfig" = HSN_CFG):
    """Ajoute les lignes du jour à l'historique + met à jour les fiches produit."""
    DATA_DIR.mkdir(exist_ok=True)
    today = date.today().isoformat()
    records = [_row_record(r, today) for r in rows]

    cols = PRICE_COLS
    if cfg.slug == "krc":
        cols = PRICE_COLS + ["Vente limitée"]
        for rec, source in zip(records, rows):
            rec["Vente limitée"] = source.get("vente_limitee", False)
    _migrate_header(cfg.prices_path, cols)
    _drop_today_duplicates(cfg.prices_path, records, today, cols)
    new_file = not cfg.prices_path.exists()
    with cfg.prices_path.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        if new_file:
            w.writerow(cols)
        for rec in records:
            w.writerow([_fmt_cell(rec.get(h)) for h in cols])

    save_products(records, cfg)


def _drop_today_duplicates(path: Path, records: list, today: str, cols: list) -> None:
    """Rend `append_rows` idempotent : la CI relance un tracker en échec, et un
    tracker peut planter APRÈS avoir écrit (dans `generate_dashboard` p. ex.).
    Les lignes du jour déjà présentes pour un même (produit, taille) sont
    remplacées par les nouvelles au lieu d'être dupliquées. Les autres lignes du
    jour sont gardées : une relance partielle complète, elle n'efface pas."""
    keys = {(r.get("Produit") or "", r.get("Taille") or "") for r in records}
    old = _read_csv(path)
    keep = [r for r in old
            if not (r.get("Date") == today and (r.get("Produit") or "", r.get("Taille") or "") in keys)]
    if len(keep) == len(old):
        return
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        for rec in keep:
            w.writerow([rec.get(c, "") for c in cols])


def _migrate_header(path: Path, cols: list) -> None:
    """Si HEADERS a changé (colonne ajoutée/renommée), réécrit le CSV avec le
    nouvel en-tête — les anciennes lignes ont la nouvelle colonne vide. Sans ça,
    les lignes ajoutées seraient décalées par rapport à l'en-tête existant."""
    if not path.exists():
        return
    with path.open(encoding="utf-8", newline="") as f:
        header = next(csv.reader(f), None)
    if header == cols:
        return
    old = _read_csv(path)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        for rec in old:
            w.writerow([rec.get(c, "") for c in cols])


def save_products(records: list, cfg: "SiteConfig"):
    """Upsert des fiches produit par URL. Une valeur vide ne remplace jamais une
    valeur connue : un échec ponctuel de parsing des ingrédients ne doit pas
    effacer la fiche."""
    cols = ["URL"] + PRODUCT_COLS
    products = {rec["URL"]: rec for rec in _read_csv(cfg.products_path)}
    for rec in records:
        url = rec.get("URL") or ""
        if not url:
            continue
        cur = products.setdefault(url, {c: "" for c in cols} | {"URL": url})
        for c in PRODUCT_COLS:
            val = _fmt_cell(rec.get(c))
            if val:
                cur[c] = val
    DATA_DIR.mkdir(exist_ok=True)
    with cfg.products_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        for url in sorted(products):
            w.writerow([products[url].get(c, "") for c in cols])


def export_excel(cfg: "SiteConfig" = HSN_CFG, path: Path = None) -> Path:
    """Exporte l'historique complet en .xlsx pour le consulter dans Excel
    (fichier non versionné, dans exports/). Usage : python build.py --excel"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    path = path or (ROOT_DIR / "exports" / f"{cfg.slug}_prices.xlsx")
    path.parent.mkdir(exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Historique"
    ws.freeze_panes = "A2"
    ws.append(HEADERS)
    for col, width in enumerate(COL_WIDTHS, start=1):
        cell = ws.cell(row=1, column=col)
        cell.fill = PatternFill("solid", fgColor="1F4E79")
        cell.font = Font(bold=True, color="FFFFFF")
        ws.column_dimensions[get_column_letter(col)].width = width
    for r in load_rows(cfg):
        ws.append([r[h] for h in HEADERS])
    wb.save(path)
    return path


# ── Scraping helpers ──────────────────────────────────────────────────────────
def parse_port_line(text: str) -> dict:
    for line in text.split("\n"):
        m = PORT_RE.search(line)
        if m:
            return {
                "ddm":          m.group(1),
                "portions":     m.group(2),
                "cout_portion": m.group(3),
                "px_kg":        m.group(4),
            }
    return {}


def extract_spconfig(page_source: str):
    m = re.search(
        r'initConfigurableOptions\s*\(\s*[\'"][\d]+[\'"]\s*,\s*(\{)', page_source
    )
    if not m:
        return None
    # Utilise json.JSONDecoder.raw_decode qui suit la syntaxe JSON (échappements,
    # strings, etc.) et retourne la position de fin — bien plus fiable que de
    # compter naïvement les `{`/`}`, qui se casse quand le JSON embarque des SVG
    # inline contenant des accolades dans des paths.
    try:
        obj, _ = json.JSONDecoder().raw_decode(page_source, m.start(1))
        return obj
    except json.JSONDecodeError:
        return None


def build_option_price_map(spconfig: dict) -> dict:
    op = spconfig.get("optionPrices", {})
    mapping = {}
    for attr in spconfig.get("attributes", {}).values():
        for opt in attr.get("options", []):
            opt_id = str(opt.get("id", ""))
            for pid in opt.get("products", []):
                pid_s = str(pid)
                if pid_s in op:
                    fp = op[pid_s].get("finalPrice", {}).get("amount")
                    if fp is not None:
                        mapping[opt_id] = fp
    return mapping


# ── Extraction nutrition / AA / ingrédients ───────────────────────────────────
_NUM_RE = re.compile(r'([\d,\.]+)')
_KCAL_RE = re.compile(r'([\d,\.]+)\s*Kcal', re.IGNORECASE)


def _parse_num(text):
    if not text:
        return None
    t = str(text).strip()
    m = _KCAL_RE.search(t)  # priorité aux Kcal pour la valeur énergétique
    if m:
        return float(m.group(1).replace(",", "."))
    m = _NUM_RE.search(t)
    if m:
        return float(m.group(1).replace(",", "."))
    return None


_TABLES_JS = r"""() => {
    const findHeading = (t) => {
        let p = t.parentElement;
        while (p) {
            const hs = p.querySelectorAll(':scope h1, :scope h2, :scope h3, :scope h4');
            let last = null;
            for (const h of hs) {
                if (t.compareDocumentPosition(h) & Node.DOCUMENT_POSITION_PRECEDING) last = h;
            }
            if (last) return last.innerText.trim();
            p = p.parentElement;
        }
        return '';
    };
    return Array.from(document.querySelectorAll('table')).map(t => ({
        heading: findHeading(t),
        rows: Array.from(t.rows).map(r =>
            Array.from(r.cells).map(c => c.innerText.trim())
        ),
    }));
}"""

_INGREDIENTS_JS = r"""() => {
    const headers = Array.from(document.querySelectorAll('p, h2, h3, h4, span, strong'))
        .filter(el => el.textContent.trim() === 'Ingrédients');
    for (const h of headers) {
        let next = h.nextElementSibling;
        while (next && !next.innerText?.trim()) next = next.nextElementSibling;
        if (next && next.innerText.trim().length > 20) {
            return next.innerText.trim();
        }
    }
    return '';
}"""


def _parse_nutrition(tables):
    """Extrait les valeurs nutritionnelles depuis les tables HTML.

    - Pour whey : col[2] = pour 100g (priorité).
    - Pour omega3 / créatine (table à 2 colonnes) : col[1] = par dose/capsule.
    - Détecte aussi EPA / DHA (mg/dose) et créatine (g/dose).
    """
    out = {}
    for tbl in tables:
        h = tbl["heading"].lower()
        if "nutritionnel" not in h and "valeurs nutrit" not in h and "composition" not in h:
            continue
        for row in tbl["rows"][1:]:
            if len(row) < 2:
                continue
            label = row[0].lower()
            # Pour whey on prend col[2] (per 100g) ; sinon on retombe sur col[1]
            val = _parse_num(row[2]) if len(row) >= 3 else None
            if val is None:
                val = _parse_num(row[1])
            if val is None:
                continue
            # Macros (whey)
            if "valeur" in label or "énerg" in label or "energ" in label:
                out["energie_kcal_100g"] = val
            elif "protéin" in label or "protein" in label:
                out["proteines_100g"] = val
            elif "sucre" in label:
                out["sucres_100g"] = val
            elif "glucides" in label or "hydrates" in label or "carbon" in label:
                out["glucides_100g"] = val
            elif "satur" in label:
                out["lipides_satures_100g"] = val
            elif "graisse" in label or "lipide" in label:
                out["lipides_100g"] = val
            elif "sel" in label or "sodium" in label:
                out["sel_100g"] = val
            # Omega-3
            elif "epa" in label or "eicosapent" in label or "icosapent" in label:
                out["epa_mg_dose"] = val
            elif "dha" in label or "docosahexa" in label:
                out["dha_mg_dose"] = val
            # Créatine (g/dose) — convertit mg → g si l'unité est en milligrammes
            elif ("créatine" in label or "creatine" in label) and "kreatin" not in label:
                raw = row[2] if len(row) >= 3 else row[1]
                raw_l = str(raw).lower()
                if "mg" in raw_l and " g" not in raw_l.replace("mg", ""):
                    out["creatine_g_dose"] = round(val / 1000.0, 2)
                else:
                    out["creatine_g_dose"] = val
        break
    return out


def _parse_amino_acids(tables):
    """Extrait le profil AA (mg/100g) depuis les tables HTML."""
    out = {}
    for tbl in tables:
        h = tbl["heading"].lower()
        if "acide" not in h or "amin" not in h:
            continue
        for row in tbl["rows"][1:]:
            if len(row) == 1:
                m = re.match(r'(.+?)([\d\.,]+)\s*mg', row[0])
                if m:
                    out[m.group(1).strip()] = float(m.group(2).replace(",", "."))
            elif len(row) >= 2:
                m = re.search(r'([\d\.,]+)\s*mg', row[1])
                if m:
                    out[row[0].strip()] = float(m.group(1).replace(",", "."))
        break
    return out


async def extract_nutrition_data(page) -> dict:
    """Récupère nutrition /100g + acides aminés + ingrédients (1× par produit)."""
    # Scroll pour déclencher le lazy-load des tables
    for _ in range(6):
        await page.evaluate("window.scrollBy(0, 1200)")
        await page.wait_for_timeout(150)

    tables = await page.evaluate(_TABLES_JS)
    ingredients = await page.evaluate(_INGREDIENTS_JS) or ""
    return {
        "nutrition": _parse_nutrition(tables),
        "amino_acids": _parse_amino_acids(tables),
        "ingredients": ingredients,
    }


SWEETENER_LABELS = {
    "sucralose":      "Sucralose",
    "stevia":         "Stévia",
    "acesulfame_k":   "Acésulfame-K",
    "aspartame":      "Aspartame",
    "sans_edulcorant": "Sans édulcorant",
}

WHEY_TYPE_LABELS = {
    "isolat_cfm":  "Isolat CFM (filtration à froid)",
    "hydrolysat":  "Hydrolysat",
    "isolat":      "Isolat",
    "concentre":   "Concentré",
    "native":      "Native",
    "caseine":     "Caséine",
    "vegetal":     "Végétal",
    "mix":         "Mix protéines",
    "enzyme":      "Enzymes digestives",
}


def _detect_sweeteners(ingredients: str, name: str) -> list:
    """Détecte les édulcorants à partir des ingrédients et du nom du produit.

    Liste de tags possibles : sucralose, stevia, acesulfame_k, aspartame, sans_edulcorant.
    Plusieurs tags peuvent être renvoyés (ex : sucralose + stevia).
    """
    s = (ingredients or "").lower()
    name_l = (name or "").lower()
    out = []
    if "sucralose" in s:
        out.append("sucralose")
    if "stévi" in s or "stevi" in s or "glycoside" in s:
        out.append("stevia")
    if "acésulf" in s or "acesulf" in s:
        out.append("acesulfame_k")
    if "aspartame" in s:
        out.append("aspartame")
    if not out:
        # Pas d'édulcorant détecté → considéré "sans édulcorant" (sauf si le mot
        # "édulcorant" apparaît mais qu'on n'a pas matché — alors on s'abstient).
        if s.strip() and "édulcorant" not in s and "edulcorant" not in s:
            out.append("sans_edulcorant")
        elif "sans édulcorant" in name_l or "sans edulcorant" in name_l:
            out.append("sans_edulcorant")
    return out


# La marque identifie cette fiche comme « Whey Isolate Native » dans son
# catalogue. Conserver le nom court du CSV, clé de l’historique par parfum.
RAPTOR_NATIVE_URL = "https://raptornutrition.fr/products/whey-isolate-lait-francais"


def _product_whey_types(ingredients, name, url):
    if url.partition("?")[0].rstrip("/") == RAPTOR_NATIVE_URL:
        name = f"{name} Whey Isolate Native"
    return _detect_whey_type(ingredients, name)


def _detect_whey_type(ingredients: str, name: str) -> list:
    """Détecte le type de protéine (isolat / hydrolysat / CFM / native / végétal …).

    Combine ingrédients + nom du produit. Plusieurs tags possibles (ex : isolat_cfm + hydrolysat).
    """
    s = (ingredients or "").lower()
    name_l = (name or "").lower()
    combined = f"{s} {name_l}"
    out = []

    is_cfm = (
        "cfm" in combined
        or "cross flow" in combined
        or "cross-flow" in combined
        or "extrait à froid" in combined
        or "extraction à froid" in combined
        or "filtration à froid" in combined
        or "microfiltration" in combined
    )
    if is_cfm:
        out.append("isolat_cfm")
    if "hydrolys" in combined:
        out.append("hydrolysat")
    # Frontière de mot obligatoire : "native" en sous-chaîne matche des noms de
    # gamme qui n'ont rien à voir (ex. "EVONATIVE CASEIN LACPRODAN MICELPURE",
    # une caséine micellaire, était taguée `native` → gamme Supérieure à tort).
    if re.search(r"\bnati(?:ve|fs?)\b", combined) or re.search(r"\bnatives\b", combined):
        out.append("native")
    # "casein" couvre l'anglais et le français sans accent ; "caséine" a l'accent.
    # Sans la forme courte, "EVONATIVE CASEIN (Lacprodan® MicelPure™)" n'était pas
    # reconnu comme caséine du tout.
    if "casein" in combined or "caséine" in combined or "peptopro" in combined:
        out.append("caseine")
    # Végétal : soja / pois / riz / chanvre / avoine / vegan. La protéine de riz
    # est une source végétale à part entière (ex. "CONCENTRÉ DE PROTÉINES DE RIZ
    # COMPLET") → on détecte la mention explicite "protéine(s) de riz" / "rice
    # protein" / "riz complet", sans confondre avec la "crème de riz" (glucides).
    # "soja" seul est trop large : la "lécithine de soja" est un simple émulsifiant
    # (ex. Impact Whey Protein, base lactosérum) et ne doit PAS taguer le produit
    # comme végétal — on exige une mention explicite de protéine de soja.
    has_soy_protein = (
        "protéine de soja" in combined or "protéines de soja" in combined
        or "proteine de soja" in combined or "proteines de soja" in combined
        or "isolat de soja" in combined or "soy protein" in combined
        or "soja texturé" in combined
    )
    if (
        has_soy_protein or "vegan" in combined or "végan" in combined
        or "pois" in s or "chanvre" in combined
        or "protéine de pois" in combined or "protéines de pois" in combined
        or "pea protein" in combined
        or "protéine de riz" in combined or "protéines de riz" in combined
        or "protein de riz" in combined or "rice protein" in combined
        or "riz complet" in combined
    ):
        out.append("vegetal")
    if "concentré" in combined or "concentrate" in combined or "concentree" in combined:
        out.append("concentre")
    if ("isolat" in combined or "isolate" in combined) and "isolat_cfm" not in out:
        out.append("isolat")
    # Mix si plusieurs sources de protéines distinctes (très spécifique)
    if "mix" in name_l and "protéines" in name_l:
        out.append("mix")
    # Enzymes digestives : marque DigeZyme® ou mention explicite
    if "digezyme" in combined or "enzyme" in combined:
        out.append("enzyme")
    return out


OMEGA3_TYPE_LABELS = {
    "form_tg":   "Triglycéride (TG)",
    "form_ee":   "Ester éthylique (EE)",
    "ifos":      "Mention IFOS",
}

CREATINE_TYPE_LABELS = {
    "creapure":   "Creapure®",
    "monohydrate": "Monohydrate",
    "mesh_100":   "100 mesh",
    "mesh_200":   "200 mesh",
    "mesh_500":   "500 mesh (ultra-fine)",
}


def _detect_product_type(url: str) -> str:
    """Déduit le type de produit (whey / omega3 / creatine) depuis l'URL."""
    if not url:
        return "whey"
    u = url.lower()
    if "omega-3" in u or "/omega" in u or "huile-de-poisson" in u:
        return "omega3"
    if "creatine" in u or "créatine" in u or "creapure" in u or "monohydrate" in u:
        return "creatine"
    return "whey"


def _detect_omega3_tags(name: str, ingredients: str) -> list:
    s = f"{(name or '').lower()} {(ingredients or '').lower()}"
    out = []
    if " tg" in s or "(tg)" in s or "triglycéride" in s or "triglyceride" in s:
        out.append("form_tg")
    if " ee" in s or "(ee)" in s or "ester éthyl" in s or "ester ethyl" in s:
        out.append("form_ee")
    if "ifos" in s:
        out.append("ifos")
    return out


def _detect_creatine_tags(name: str, ingredients: str) -> list:
    s = f"{(name or '').lower()} {(ingredients or '').lower()}"
    out = []
    if "creapure" in s:
        out.append("creapure")
    if "monohydrat" in s:
        out.append("monohydrate")
    if "100 mesh" in s or "100mesh" in s:
        out.append("mesh_100")
    if "200 mesh" in s or "200mesh" in s:
        out.append("mesh_200")
    if "500 mesh" in s or "500mesh" in s or "ultra-fin" in s or "ultra fin" in s:
        out.append("mesh_500")
    return out


CAPS_RE = re.compile(r'(\d+)\s*(?:caps?|capsule|gélule|gelules?|softgel|comprim|tabl)', re.IGNORECASE)


def _parse_size_caps(label: str):
    """Parse '60 capsules' / '120 caps' / '90 softgels' → nombre de capsules."""
    if not label:
        return None
    m = CAPS_RE.search(label)
    return int(m.group(1)) if m else None


def load_manual_tags() -> dict:
    """Charge tags.json (annotations utilisateur) si présent.

    Format attendu :
        {
          "PRODUIT NAME": {
            "labels": ["favori", "à tester"],
            "note": "texte libre"
          }
        }
    """
    if not TAGS_PATH.exists():
        return {}
    try:
        return json.loads(TAGS_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        print(f"  [warn] tags.json illisible : {e}")
        return {}


def _detect_category(prot_per_100g) -> str:
    """Catégorise un produit selon sa teneur en protéines pour 100g.

    - Whey : >= 70% (whey isolat / hydrolysat / concentré pur)
    - Aliments enrichis : 30-70% (mix avec glucides/fibres : oats, smoothies, riz)
    - Autres : < 30% ou inconnu (à investiguer)
    """
    if prot_per_100g is None:
        return ""
    if prot_per_100g >= 70:
        return "Whey"
    if prot_per_100g >= 30:
        return "Aliments enrichis"
    return "Autres"


def _compute_protein_costs(px_kg, prot_per_100g, leucine_mg_per_100g=None):
    """Calcule prix/kg protéine, coût/30g protéine, et coût/3g leucine (seuil anabolique)."""
    if px_kg is None or not prot_per_100g:
        return None, None, None
    ratio = prot_per_100g / 100.0
    if ratio <= 0:
        return None, None, None
    px_kg_prot = round(px_kg / ratio, 2)
    cout_30g = round(px_kg_prot * 0.030, 3)
    # Coût pour atteindre 3g de leucine (seuil de stimulation MPS)
    cout_3g_leu = None
    if leucine_mg_per_100g and leucine_mg_per_100g > 0:
        # px_kg = €/kg produit ; leucine_mg/100g → leucine_g/kg = leucine_mg / 100
        leucine_g_per_kg = leucine_mg_per_100g / 100.0
        cout_3g_leu = round(px_kg / leucine_g_per_kg * 3.0, 3)
    return px_kg_prot, cout_30g, cout_3g_leu


class MerchantRefused(Exception):
    """Suspend le relevé entier du marchand sans écrire de données partielles."""


async def catalogue_page(browser, *, hsn=False):
    agent = "VraiPrix/1.0 (+https://vrai-prix.atilago.workers.dev/)"
    if hsn:
        # Conserver la version réelle du moteur et identifier le collecteur.
        session = await browser.new_browser_cdp_session()
        agent = (await session.send("Browser.getVersion"))["userAgent"] + " " + agent
        await session.detach()
    context = await browser.new_context(
        user_agent=agent,
        locale="fr-FR", timezone_id="Europe/Paris",
        viewport={"width": 1366, "height": 900}, service_workers="block",
    )
    page = await context.new_page()
    session = await context.new_cdp_session(page)
    await session.send("Network.enable")
    await session.send("Network.setBlockedURLs", {
        "urls": [f"*.{ext}{suffix}" for ext in SKIP_EXTENSIONS for suffix in ("", "?*")]
    })
    return page


async def visit(page, url, timeout):
    # Une seule navigation à la fois, au moins une seconde entre deux fiches.
    if page.url != "about:blank":
        await asyncio.sleep(1)
    response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout)
    if response and response.status in (403, 429):
        raise MerchantRefused(f"HTTP {response.status}")
    if not response or not response.ok:
        raise ValueError(f"Navigation HTTP {response.status if response else 'sans réponse'}")
    if BLOCKED_NAME_RE.search(await page.title()):
        raise MerchantRefused("Accès refusé")


async def dismiss_cookie_popup(page, selector="#didomi-notice-disagree-button") -> None:
    """Refuser les cookies facultatifs lorsque le marchand propose ce choix."""
    try:
        if await page.is_visible(selector):
            await page.click(selector, timeout=1_500)
    except PlaywrightTimeout:
        pass


async def get_product_urls(page, category_urls: list) -> list:
    seen, urls = set(), []
    for cat_url in category_urls:
        try:
            await visit(page, cat_url, PAGE_TIMEOUT)
            try:
                await page.wait_for_selector('a.product-item-link, .product-item-info a', timeout=8_000)
            except PlaywrightTimeout:
                pass
            await dismiss_cookie_popup(page)
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await page.wait_for_timeout(600)
            links = await page.evaluate("""() =>
                Array.from(document.querySelectorAll('a.product-item-link, .product-item-info a'))
                    .map(a => a.href)
                    .filter(h => h.startsWith("https://www.hsnstore.fr/"))
                    .filter(h => h.includes('/marques/') ||
                                 (h.includes('/proteines/') && h.split('/').length > 5))
            """)
            added = 0
            for link in links:
                clean = link.split("?")[0].split("#")[0].rstrip("/")
                if clean not in seen:
                    seen.add(clean)
                    urls.append(clean)
                    added += 1
            print(f"  {cat_url.split('fr/')[-1]:50} +{added}")
        except MerchantRefused:
            raise
        except Exception as e:
            print(f"  Erreur catégorie : {type(e).__name__}")
    return urls


SIZE_EXCLUDE_RE = re.compile(r'monodose|pack', re.IGNORECASE)
SIZE_KG_RE = re.compile(r'(\d+(?:[\.,]\d+)?)\s*([Kk]?[Gg])')


def _parse_size_kg(label: str):
    """Parse '500g' / '1Kg' / '2Kg' → poids en kg (float)."""
    if not label:
        return None
    m = SIZE_KG_RE.match(label.strip())
    if not m:
        return None
    val = float(m.group(1).replace(",", "."))
    unit = m.group(2).lower()
    return val if unit.startswith("k") else val / 1000


def _enrich_row(row: dict, nutri: dict, ptype: str = None) -> dict:
    """Ajoute nutrition + acides aminés + métriques selon le type de produit.

    `ptype` (whey/omega3/creatine) peut être fourni explicitement — utile pour les
    sites où l'URL ne révèle pas le type (MyProtein). À défaut, déduit de l'URL.
    """
    n = nutri.get("nutrition", {})
    aa = nutri.get("amino_acids", {})
    row["amino_acids"] = aa
    row["ingredients"] = nutri.get("ingredients", "")
    row.update(n)

    if ptype is None:
        ptype = _detect_product_type(row.get("url", ""))
    row["type_produit"] = ptype

    px_kg = _to_float(row.get("px_kg"))
    price = _to_float(row.get("price"))

    if ptype == "whey":
        leucine = aa.get("L-Leucine") or aa.get("Leucine")
        px_kg_prot, cout_30g, cout_3g_leu = _compute_protein_costs(
            px_kg, n.get("proteines_100g"), leucine
        )
        row["px_kg_proteine"]    = px_kg_prot
        row["cout_30g_proteine"] = cout_30g
        row["cout_3g_leucine"]   = cout_3g_leu
        row["categorie"]         = _detect_category(n.get("proteines_100g"))
        # Sanity check protéine — uniquement détection d'erreur de parsing
        # (pas de filtre par catégorie : les Aliments enrichis 30-70% sont légitimes).
        prot = n.get("proteines_100g")
        if prot is not None and not (PROT_MIN_PCT <= prot <= PROT_MAX_PCT):
            log_error(
                row.get("url", "?"),
                f"Protéine hors bornes parse : {prot}g/100g hors [{PROT_MIN_PCT};{PROT_MAX_PCT}] "
                f"(taille={row.get('size','?')}) — vérifier extraction nutrition"
            )

    elif ptype == "omega3":
        # €/g d'EPA+DHA = prix / (capsules_pack × (EPA+DHA mg/cap) / 1000)
        # Les oméga vegan (algues) n'ont parfois que du DHA (pas d'EPA) → on calcule
        # quand même la métrique avec ce qui est présent pour ne pas les exclure.
        caps = _parse_size_caps(row.get("size", ""))
        row["epa_mg_dose"], row["dha_mg_dose"] = _omega_per_capsule(
            row.get("url"), n.get("epa_mg_dose"), n.get("dha_mg_dose"))
        epa = row["epa_mg_dose"] or 0
        dha = row["dha_mg_dose"] or 0
        if (epa or dha) and caps and price:
            total_g = caps * (epa + dha) / 1000.0
            if total_g > 0:
                row["cout_g_epa_dha"] = round(price / total_g, 3)
        # px_kg synthétique : capsule 1000mg → 1g d'huile/cap
        # → 1 kg d'huile = 1000 caps. px_kg = price × 1000 / caps
        cap_mg = 1000  # par défaut HSN affiche "1000mg" dans le nom
        m = re.search(r'(\d+)\s*mg', (row.get("name") or ""), re.IGNORECASE)
        if m:
            cap_mg = float(m.group(1))
        if caps and price and cap_mg:
            px_kg_oil = price / (caps * cap_mg / 1_000_000.0)
            row["px_kg"] = f"{px_kg_oil:.2f} €"
        row["categorie"] = "Oméga-3"

    elif ptype == "creatine":
        # €/kg de poudre, calculé sur le poids net indiqué
        size_kg = _parse_size_kg(row.get("size", ""))
        if size_kg and price:
            row["cout_kg_creatine"] = round(price / size_kg, 2)
        row["categorie"] = "Créatine"

    return row


# Formulaire d'ajout au panier du produit principal. Les produits associés ont
# `product_related_addtocart_form_*` : le préfixe exact les exclut.
_MAIN_FORM_SEL = 'form[id^="product_addtocart_form"]'

# Prix affiché du produit principal pour la variante sélectionnée (texte
# « 18,45 € »). `#product-price-<id>` est mis à jour en JS au changement de
# taille. Les `[data-price-type=finalPrice]` de `.product-info-main` sont
# ceux des produits associés et ne bougent pas — ne pas les utiliser.
_MAIN_PRICE_JS = r"""() => {
    const pid = document.querySelector('form[id^="product_addtocart_form"] input[name="product"]')?.value;
    const el = (pid && document.querySelector('#product-price-' + pid + ' .price'))
        || document.querySelector('#sticky-add-to-cart .final-price .price');
    return el ? el.innerText.trim() : '';
}"""

_STOCK_CHECK_JS = r"""() => {
    // HSN n'utilise pas les sélecteurs Magento standards (.stock.unavailable,
    // #product-addtocart-button) — ils ont leur propre design Tailwind. Les
    // signaux fiables observés (2026-05) sont :
    //
    //   1. #addtocart-wrapper : sur la variante OOS, le bouton "Ajouter
    //      maintenant" est remplacé par un bouton "Rupture de stock,
    //      Préviens-moi!" + un message "Prévenez-moi lorsque le produit
    //      sera disponible". Très fiable, scoping naturel au produit principal.
    //
    //   2. .product-info-main .stock-info-container : "En stock. Expédition
    //      immédiate." (in-stock) vs "Temporairement en rupture de stock" (OOS).
    //      Attention : les cross-sells ont aussi des .stock-info-container,
    //      d'où le scope à .product-info-main.
    //
    // Le check tourne après chaque sélection de variante (legacy click ou
    // select_option), donc l'état reflète la variante COURANTE, pas une autre.

    // Signal #1 — le wrapper addtocart
    const cartWrap = document.querySelector('#addtocart-wrapper');
    if (cartWrap) {
        const txt = cartWrap.innerText || '';
        if (/rupture|pr.viens.moi|pr.venez.moi.lorsque/i.test(txt)) return false;
    }

    // Signal #2 — .stock-info-container scopé à .product-info-main
    const main = document.querySelector('.product-info-main');
    if (main) {
        const stockInfo = main.querySelector('.stock-info-container');
        if (stockInfo) {
            const txt = stockInfo.innerText || '';
            if (/rupture|temporairement|indisponible|hors stock/i.test(txt)) return false;
        }
    }

    // Fallback : Magento standard (au cas où HSN reverse ou pour anciennes versions)
    if (document.querySelector('.product-info-main .stock.unavailable, [data-product-info] .stock.unavailable')) {
        return false;
    }

    return true;
}"""


def configured_weights(config, product_id, *, details=False):
    """Variantes du produit principal, pour le parfum affiché par défaut."""
    if not config or not product_id:
        return None
    # Après initialisation, le formulaire contient parfois le SKU sélectionné.
    selected = config.get("index", {}).get(str(product_id))
    if str(config.get("productId")) != str(product_id) and not selected:
        return None
    attrs = config.get("attributes", {})
    weight = next((k for k, a in attrs.items() if a.get("code") in ("content_weight", "content_size")), None)
    if not weight:
        return None
    defaults = selected or config.get("defaultValues") or {}
    result = []
    for option in attrs[weight]["options"]:
        label = option["label"].strip()
        kg = _parse_size_kg(label) if SIZE_KG_RE.fullmatch(label) else None
        if not kg and not re.fullmatch(r"\d+ softgels|\d+ml|1 boîte \(\d+x\d+g\)", label):
            continue
        oid = str(option["id"])
        # Une taille peut référencer plusieurs dizaines de parfums à des prix différents.
        matches = [str(pid) for pid in option["products"]
                   if config["index"].get(str(pid), {}).get(weight) == oid
                   and all(defaults.get(k) and config["index"][str(pid)].get(k) == defaults[k]
                           for k in attrs if k != weight)]
        available = ((config.get("salable") or {}).get(weight) or {}).get(oid)
        if available is None and len(matches) == 1:
            excluded = ((config.get("notSalable") or {}).get(weight) or {}).get(oid, {})
            if matches[0] in (excluded.values() if isinstance(excluded, dict) else excluded):
                available = []
        if len(matches) != 1 or not isinstance(available, list):
            continue
        pid = matches[0]
        amount = config["optionPrices"][pid]["finalPrice"]["amount"]
        qty = config.get("stockQty", {}).get(pid)
        stock = pid in map(str, available)
        if not (0 < amount < 100000) or qty is None or stock != (qty > 0):
            continue
        price = f"{amount:.2f}"
        row = {"size": label.replace(" ", "") if kg else label, "price": price, "en_stock": stock}
        if kg:
            row["px_kg"] = f"{float(price) / kg:.2f}"
        if details:
            info = config.get("additionalInfo", {}).get(pid, {})
            portions = re.search(r"Port\.: *(\d+)", info.get("servs") or "")
            expiry = re.search(r"\d{2}/\d{2}/\d{4}", info.get("expiry_date") or "")
            if expiry:
                row["ddm"] = expiry[0]
            if portions and int(portions[1]):
                row["portions"] = int(portions[1])
                row["cout_portion"] = round(float(price) / row["portions"], 2)
        result.append(row)
    return result


async def scrape_product(page, url: str) -> list:
    results = []
    try:
        await visit(page, url, PAGE_TIMEOUT)
        try:
            await page.wait_for_selector('h1', timeout=10_000)
        except PlaywrightTimeout:
            pass
        await dismiss_cookie_popup(page)

        name = await page.evaluate(
            "document.querySelector('h1.page-title span, h1[itemprop=\"name\"]')"
            "?.innerText?.trim() || document.querySelector('h1')?.innerText?.trim() || ''"
        )

        if BLOCKED_NAME_RE.search(name):
            raise MerchantRefused("Accès refusé")
        html = await page.content()
        spconfig = extract_spconfig(html)
        option_price_map = build_option_price_map(spconfig) if spconfig else {}

        # Nutrition / AA / ingrédients : 1× par produit (identique sur toutes les tailles)
        nutri = await extract_nutrition_data(page)

        # Méthode legacy : inputs super_attribute (radio/checkbox), cherchés dans
        # le SEUL formulaire du produit principal. La page embarque des produits
        # associés (`product_related_addtocart_form_*`) avec leurs propres
        # variantes : chercher dans tout le document les mélangeait au produit.
        sizes = await page.evaluate("""() => {
            const scope = document.querySelector(%s) || document;
            return Array.from(scope.querySelectorAll('input[name*="super_attribute"]')).map(i => ({
                kind: 'input',
                value: i.value,
                id: i.id,
                label: (document.querySelector('label[for="' + i.id + '"]') || i.closest('label'))
                    ?.innerText?.trim()
            })).filter(s => s.label);
        }""" % json.dumps(_MAIN_FORM_SEL))

        # Méthode actuelle (HSN ~2025+) : <select id="selectProductSimple"> avec
        # options du type "EVOCLEAR HYDRO 1Kg ANANAS" — on groupe par taille.
        # Même règle de périmètre : les selects des produits associés listent
        # d'AUTRES références (« Isolat de soja 2.0 2kg bonbon… » sur la fiche
        # soja elle-même) — c'est ce qui produisait des tailles « 2kg » sans le
        # 500g, prix vide, dans l'historique depuis 2026-07-30.
        if not sizes:
            log_error(url, "Aucun input de variante dans le formulaire principal → méthode <select>")
            variants = await page.evaluate(r"""() => {
                const scope = document.querySelector(%s) || document;
                return Array.from(scope.querySelectorAll('#selectProductSimple option, select.select-product option'))
                    .map(o => ({sku: o.value, text: (o.textContent || '').trim()}))
                    .filter(o => o.sku && o.text && !/Sélectionnez/i.test(o.text));
            }""" % json.dumps(_MAIN_FORM_SEL))
            size_re = re.compile(r'(\d+(?:[\.,]\d+)?\s*[Kk]?[Gg])')
            by_size = {}
            for v in variants:
                # Exclure les variantes Monodose / Pack au niveau du texte complet
                if SIZE_EXCLUDE_RE.search(v["text"]):
                    continue
                m = size_re.search(v["text"])
                if not m:
                    continue
                sz_label = m.group(1).strip().replace(" ", "")  # "1 Kg" → "1Kg"
                if sz_label not in by_size:
                    by_size[sz_label] = v["sku"]
            sizes = [
                {"kind": "select", "sku": sku, "label": sz}
                for sz, sku in by_size.items()
            ]

        # Exclure les tailles Monodose / Pack
        sizes = [s for s in sizes if not SIZE_EXCLUDE_RE.search(s["label"])]

        if not sizes:
            product_id = await page.evaluate(
                "sel => document.querySelector(sel)?.querySelector('input[name=product]')?.value",
                _MAIN_FORM_SEL)
            weights = configured_weights(spconfig, product_id)
            if weights is not None:
                return [_enrich_row(dict(row, name=name, url=url), nutri) for row in weights]
            text = await page.evaluate("document.body.innerText")
            port_data = parse_port_line(text)
            # Le premier `[data-price-type=finalPrice]` du document peut être
            # celui d'un produit associé : prix du produit principal d'abord.
            price_raw = await page.evaluate(_MAIN_PRICE_JS) or await page.evaluate(
                "document.querySelector('[data-price-type=\"finalPrice\"] .price')?.innerText || ''"
            )
            en_stock = await page.evaluate(_STOCK_CHECK_JS)
            row = {
                "name": name, "url": url, "size": "Unique",
                "price": _clean(price_raw), "en_stock": en_stock, **port_data,
            }
            results.append(_enrich_row(row, nutri))
            return results

        for sz in sizes:
            price_str = None
            if sz.get("kind") == "input":
                # Legacy : click sur label
                price_amount = option_price_map.get(sz["value"])
                try:
                    await page.click(f'label[for="{sz["id"]}"]', timeout=5_000)
                except Exception:
                    # Libellé englobant (sans `for`) : on clique l'input lui-même.
                    await page.evaluate("id => document.getElementById(id)?.click()", sz["id"])
                await page.wait_for_timeout(CLICK_WAIT)
                if price_amount is not None:
                    price_str = f"{price_amount:.2f}"
            else:
                # Select : prix depuis spconfig.optionPrices (keyed by SKU)
                if spconfig:
                    op = spconfig.get("optionPrices", {})
                    fp = op.get(str(sz["sku"]), {}).get("finalPrice", {}).get("amount")
                    if fp is not None:
                        price_str = f"{fp:.2f}"
                # Sélectionne l'option pour que le DOM reflète l'état stock
                # de cette variante précise (sinon on lit l'état de la variante
                # par défaut pour toutes les tailles).
                for sel in ("#selectProductSimple", "select.select-product"):
                    try:
                        await page.select_option(sel, value=str(sz["sku"]))
                        await page.wait_for_timeout(CLICK_WAIT)
                        break
                    except Exception:
                        continue

            # Filet de sécurité : prix absent du spconfig → on lit le prix affiché
            # pour la variante qu'on vient de sélectionner.
            if price_str is None:
                dom_price = _to_float(await page.evaluate(_MAIN_PRICE_JS))
                if dom_price is not None:
                    price_str = f"{dom_price:.2f}"
                log_error(url, f"Prix de « {sz['label']} » absent du spconfig "
                               f"({len(option_price_map)} options connues) → page : {price_str}")

            # Stock par variante (après sélection/click).
            en_stock = await page.evaluate(_STOCK_CHECK_JS)

            # Port data : seulement fiable après un click (legacy).
            # Pour les selects, on calcule px_kg nous-mêmes depuis prix/poids.
            if sz.get("kind") == "select":
                size_kg = _parse_size_kg(sz["label"])
                px_val = _to_float(price_str)
                port_data = {}
                if px_val is not None and size_kg:
                    px_kg_val = px_val / size_kg
                    port_data["px_kg"] = f"{px_kg_val:.2f} €"
            else:
                text = await page.evaluate("document.body.innerText")
                port_data = parse_port_line(text)

            row = {
                "name": name, "url": url, "size": sz["label"],
                "price": price_str, "en_stock": en_stock, **port_data,
            }
            results.append(_enrich_row(row, nutri))
            short = url.rsplit('/', 1)[-1][:28]
            stock_flag = "" if en_stock else " [OOS]"
            print(
                f"    [{short:28s}] {sz['label']:14} | {(price_str or '?'):>8} EUR | "
                f"PORT:{port_data.get('portions','?'):>4} | "
                f"PROT:{nutri['nutrition'].get('proteines_100g','?')}g | "
                f"PX/KG-PROT:{row.get('px_kg_proteine','?')}{stock_flag}"
            )

    except MerchantRefused:
        raise
    except PlaywrightTimeout:
        print(f"  Timeout : {url}")
    except Exception as e:
        print(f"  Erreur : {url} — {e}")

    return results


# ── Dashboard HTML ────────────────────────────────────────────────────────────
STALE_SIZE_DAYS = 3        # au-delà : la ligne passe "inactive" (plus vue au scrape)
INACTIVE_DROP_DAYS = 30    # au-delà : la ligne est retirée pour de bon

# Temps forts promotionnels : bande colorée sur les courbes d'évolution et, tant
# que l'événement dure, badge comparant le prix au plus bas des PROMO_REF_DAYS
# jours qui le précèdent (la référence imposée par la directive Omnibus pour
# afficher une réduction). `sites` = slugs concernés, None = tous les sites.
# Ajouter les soldes ou un Prime Day = une ligne ici.
PROMO_EVENTS = [
    {"name": "Black Friday", "start": "2026-11-23", "end": "2026-11-29", "sites": ["hsn"]},
]
PROMO_REF_DAYS = 30
PROMO_TIE_PCT = 1.0        # sous 1 % d'écart avec le plus bas 30 j : « pas mieux qu'avant »


def _site_events(cfg: "SiteConfig") -> list:
    return [e for e in PROMO_EVENTS if not e.get("sites") or cfg.slug in e["sites"]]


def _promo_check(hist: list, events: list):
    """Compare le dernier prix de `hist` (points triés par date) au plus bas des
    PROMO_REF_DAYS jours précédant l'événement en cours à cette date.

    Renvoie None hors événement ou sans historique de référence. Le prix nominal
    (pas le €/kg protéine) : c'est lui que le site annonce en promo, et la taille
    est la même de part et d'autre.
    """
    if not hist or hist[-1].get("prix") is None:
        return None
    day, price = hist[-1]["date"], hist[-1]["prix"]
    ev = next((e for e in events if e["start"] <= day <= e["end"]), None)
    if ev is None:
        return None
    ref_lo = (date.fromisoformat(ev["start"]) - timedelta(days=PROMO_REF_DAYS)).isoformat()
    ref = [h["prix"] for h in hist if ref_lo <= h["date"] < ev["start"] and h["prix"] is not None]
    if not ref:
        return None
    ref_min = min(ref)
    pct = (price - ref_min) / ref_min * 100
    return {"event": ev["name"], "ref": ref_min, "pct": round(pct, 1),
            "real": pct <= -PROMO_TIE_PCT}


def _activity_status(latest: dict) -> dict:
    """Classe chaque ligne de `latest` (keyé par (produit, taille)) en active /
    inactive, et **supprime** en place celles absentes depuis plus de
    `INACTIVE_DROP_DAYS`. Renvoie `{key: {"actif": bool, "joursAbsent": int}}`.

    Le statut est distinct de la rupture de stock (`En stock`) : un produit en
    rupture est toujours listé sur le site (on le re-scrape chaque jour, il reste
    donc *actif*), alors qu'un produit *inactif* a disparu du scrape — il n'est
    plus au catalogue, ou sa taille/son nom a changé. Deux causes observées :
      - MyProtein : le regroupement whey/oméga garde la variante (arôme) la moins
        chère par bucket (portions/gélules), et le POIDS affiché dans `Taille`
        vient de cette variante — une taille comme "625g" peut donc disparaître
        du jour au lendemain (arôme retiré, bucket gagné par un autre poids) sans
        jamais revenir.
      - HSN : le nom produit change parfois de casse/symbole ® côté site (ex.
        "...DIGEZYME®)" → "...DigeZyme®)" le 2026-07-17), ce qui crée un nouveau
        `produit` du point de vue de la clé — l'ancien nom n'est alors plus jamais
        réécrit et resterait affiché indéfiniment comme un "produit" à part avec
        un prix vieux de plusieurs semaines.
    Dans les deux cas, la ligne n'est jamais mise à jour mais reste dans `latest`
    pour toujours si on ne compare qu'à elle-même. On la compare donc à la date la
    PLUS RÉCENTE du snapshot entier (et pas seulement à celle de son propre nom de
    produit) : un produit encore réellement vendu est re-scrapé chaque jour comme
    les autres, donc sa date suit le global — seules les vraies lignes mortes
    (taille disparue, ancien nom remplacé) prennent du retard."""
    global_max_date = max((str(r.get("Date", "")) for r in latest.values()), default="")
    if not global_max_date:
        return {k: {"actif": True, "joursAbsent": 0} for k in latest}
    status = {}
    for key in list(latest):
        row_date = str(latest[key].get("Date", ""))
        try:
            gap = (date.fromisoformat(global_max_date) - date.fromisoformat(row_date)).days
        except ValueError:
            gap = 0
        if gap > INACTIVE_DROP_DAYS:
            del latest[key]
            continue
        status[key] = {"actif": gap <= STALE_SIZE_DAYS, "joursAbsent": max(gap, 0)}
    return status


def generate_dashboard(rows=None, cfg: "SiteConfig" = HSN_CFG):
    """Régénère docs/<cfg.dashboard_docs> depuis data/ (ou les rows fournies)."""
    if rows is None:
        rows = load_rows(cfg)

    # Construit l'historique complet par (produit, taille) pour les tendances
    from collections import defaultdict
    history_by_key = defaultdict(list)
    latest = {}
    for r in rows:
        size = str(r.get("Taille", ""))
        if not size or "Pack" in size or "Monodose" in size:
            continue
        # Garde la ligne si on a au moins un prix (price OU px_kg). Pour les oméga
        # en capsules, px_kg est None mais le prix existe — il faut les conserver.
        if r.get("Prix (€)") is None and r.get("Prix/kg (€)") is None:
            continue
        key = (str(r.get("Produit", "")), size)
        rdate = str(r.get("Date", ""))
        history_by_key[key].append({
            "date": rdate,
            "prix": r.get("Prix (€)"),
            "pxkg": r.get("Prix/kg (€)"),
            "pxkgProt": r.get("Prix/kg protéine (€)"),
            "cout3leu": r.get("Cout/3g leucine (€)") or r.get("Coût/3g leucine (€)"),
            "coutGOmega": r.get("Coût/g EPA+DHA (€)") or r.get("Cout/g EPA+DHA (€)"),
            "coutKgCrea": r.get("Coût/kg créatine (€)") or r.get("Cout/kg créatine (€)"),
        })
        if key not in latest or rdate >= str(latest[key].get("Date", "")):
            latest[key] = r

    activity = _activity_status(latest)

    # Calcule moyenne historique (hors dernière date) + flag deal
    events = _site_events(cfg)
    deal_meta = {}
    promo_by_key = {}
    for key, hist in history_by_key.items():
        hist.sort(key=lambda x: x["date"])
        promo_by_key[key] = _promo_check(hist, events)
        latest_date = hist[-1]["date"] if hist else None
        previous_pxp = [h["pxkgProt"] for h in hist if h["date"] != latest_date and h["pxkgProt"] is not None]
        avg = (sum(previous_pxp) / len(previous_pxp)) if previous_pxp else None
        cur = hist[-1]["pxkgProt"] if hist and hist[-1]["pxkgProt"] is not None else None
        is_deal = bool(avg and cur and cur < avg * 0.95)  # -5% sous la moyenne
        deal_meta[key] = {"avg": avg, "isDeal": is_deal, "histLen": len(hist)}

    manual_tags = load_manual_tags()

    chart_rows = []
    for r in latest.values():
        produit = str(r.get("Produit", ""))
        taille  = str(r.get("Taille", ""))
        url = str(r.get("URL", ""))
        key = (produit, taille)
        meta = deal_meta.get(key, {})
        ingr = r.get("Ingrédients") or ""
        # type_produit : si la colonne est vide (ancien historique), retomber sur l'URL
        ptype = str(r.get("Type produit") or _detect_product_type(url))
        if ptype == "whey":
            sweeteners = _detect_sweeteners(ingr, produit)
            whey_types = _product_whey_types(ingr, produit, url)
            type_tags = []
        elif ptype == "omega3":
            sweeteners, whey_types = [], []
            type_tags = _detect_omega3_tags(produit, ingr)
        elif ptype == "creatine":
            sweeteners, whey_types = [], []
            type_tags = _detect_creatine_tags(produit, ingr)
        else:
            sweeteners, whey_types, type_tags = [], [], []
        manual = manual_tags.get(produit, {}) or {}
        # Pour les oméga-3 : quantité totale d'EPA+DHA dans le pack (en grammes).
        # = capsules × (EPA+DHA mg/cap) / 1000. Sert à remplacer "€/kg" qui n'a
        # pas vraiment de sens sur des softgels, par une métrique parlante.
        g_epa_dha_pack = None
        if ptype == "omega3":
            caps = _parse_size_caps(taille)
            epa_v = r.get("EPA (mg/dose)") or 0
            dha_v = r.get("DHA (mg/dose)") or 0
            if caps and (epa_v or dha_v):
                g_epa_dha_pack = round(caps * (epa_v + dha_v) / 1000.0, 1)
        chart_rows.append({
            "date":     str(r.get("Date", "")),
            "produit":  produit,
            "taille":   taille,
            "type":     ptype,
            "prix":     r.get("Prix (€)"),
            "pxkg":     r.get("Prix/kg (€)"),
            "cout":     r.get("Cout/portion (€)") or r.get("Coût/portion (€)"),
            "portions": r.get("Portions"),
            "ddm":      str(r.get("DDM") or ""),
            "url":      url,
            "pxkgProt": r.get("Prix/kg protéine (€)"),
            "cout30":   r.get("Cout/30g protéine (€)") or r.get("Coût/30g protéine (€)"),
            "prot":     r.get("Protéines (g/100g)"),
            "cout3leu": r.get("Cout/3g leucine (€)") or r.get("Coût/3g leucine (€)"),
            "epa":         r.get("EPA (mg/dose)"),
            "dha":         r.get("DHA (mg/dose)"),
            "coutGOmega":  r.get("Coût/g EPA+DHA (€)") or r.get("Cout/g EPA+DHA (€)"),
            "gEpaDhaPack": g_epa_dha_pack,
            "creaDose":    r.get("Créatine (g/dose)"),
            "coutKgCrea":  r.get("Coût/kg créatine (€)") or r.get("Cout/kg créatine (€)"),
            "avgPxkgProt": meta.get("avg"),
            "isDeal":      meta.get("isDeal", False),
            "histLen":     meta.get("histLen", 0),
            "promo":       promo_by_key.get(key),
            "categorie":   str(r.get("Catégorie") or _detect_category(r.get("Protéines (g/100g)"))),
            "sweeteners":  sweeteners,
            "wheyTypes":   whey_types,
            "typeTags":    type_tags,
            "ingredients": ingr,
            "labels":      list(manual.get("labels", []) or []),
            "note":        str(manual.get("note", "") or ""),
            "hasIngredients": bool(ingr.strip()) if isinstance(ingr, str) else False,
            "en_stock":    r.get("En stock"), "limited": bool(r.get("Vente limitée")),
            # Statut catalogue, distinct de la rupture de stock : False = plus vu
            # au scraping depuis > STALE_SIZE_DAYS jours (retiré du catalogue,
            # taille ou nom changé). Retiré définitivement après INACTIVE_DROP_DAYS.
            "actif":       activity.get(key, {}).get("actif", True),
            "joursAbsent": activity.get(key, {}).get("joursAbsent", 0),
        })

    # Sérialise l'historique pour les courbes de tendance
    # Catégorie + type repris depuis le snapshot le plus récent (chart_rows / latest)
    cat_by_key = {(c["produit"], c["taille"]): c["categorie"] for c in chart_rows}
    type_by_key = {(c["produit"], c["taille"]): c["type"] for c in chart_rows}
    history_json_data = [
        {
            "produit":   k[0],
            "taille":    k[1],
            "categorie": cat_by_key.get(k, ""),
            "type":      type_by_key.get(k, "whey"),
            "points":    v,
        }
        for k, v in history_by_key.items()
        if len(v) >= 2  # courbe seulement si au moins 2 points
    ]

    data_json = json.dumps(chart_rows, ensure_ascii=False, default=str)
    history_json = json.dumps(history_json_data, ensure_ascii=False, default=str)
    dates = sorted({str(r["Date"]) for r in rows if r.get("Date")})
    today_str = date.fromisoformat(dates[-1]).strftime("%d/%m/%Y") if dates else "—"
    all_products = list(dict.fromkeys(r["produit"] for r in chart_rows))

    html = (
        "<!DOCTYPE html>\n"
        "<html lang='fr'>\n"
        "<head>\n"
        "<meta charset='UTF-8'>\n"
        "<meta name='viewport' content='width=device-width, initial-scale=1.0'>\n"
        f"<title>Suivi des prix {cfg.brand} — whey, créatine, oméga-3</title>\n"
        + _share_meta(
            f"Suivi des prix {cfg.brand} — whey, créatine, oméga-3",
            f"Historique quotidien des prix {cfg.brand} et coût réel : €/kg de protéine, "
            "€/g d'EPA+DHA, €/kg de créatine. Filtres, tendances, bons plans.",
            cfg.dashboard_docs) +
        "<script src='https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js'></script>\n"
        "<style>\n"
        "*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }\n"
        "body { font-family: system-ui, -apple-system, sans-serif; background: #f5f5f5;"
        " color: #222; padding: 24px; }\n"
        "h1 { font-size: 20px; font-weight: 600; margin-bottom: 4px; }\n"
        ".topnav { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 16px; }\n"
        ".topnav a { font-size: 13px; font-weight: 600; padding: 6px 12px; border-radius: 999px;"
        " background: #fff; border: 1px solid #e0e0e0; color: #185FA5; }\n"
        ".topnav a:hover { background: #E6F1FB; border-color: #B5D4F4; }\n"
        ".chart-note { font-size: 11px; color: #888; margin: -4px 0 10px; }\n"
        ".sub { font-size: 12px; color: #888; margin-bottom: 20px; }\n"
        ".cards { display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 24px; }\n"
        ".type-tabs { display: flex; gap: 4px; margin-bottom: 18px; border-bottom: 1px solid #e0e0e0; }\n"
        ".type-tabs button { background: none; border: none; padding: 10px 18px; font-size: 13px;"
        " color: #888; cursor: pointer; border-bottom: 2px solid transparent; margin-bottom: -1px;"
        " font-weight: 500; }\n"
        ".type-tabs button:hover { color: #333; }\n"
        ".type-tabs button.active { color: #185FA5; border-bottom-color: #378ADD; font-weight: 600; }\n"
        ".tab-hidden { display: none !important; }\n"
        ".card { background: #fff; border-radius: 10px; padding: 16px 20px; flex: 1;"
        " min-width: 150px; border: 0.5px solid #e0e0e0; }\n"
        ".card-label { font-size: 12px; color: #888; margin-bottom: 4px; }\n"
        ".card-value { font-size: 22px; font-weight: 600; }\n"
        ".card-sub { font-size: 11px; color: #888; margin-top: 2px; }\n"
        ".best { color: #0F6E56; }\n"
        ".section-title { font-size: 13px; font-weight: 600; color: #555; margin-bottom: 8px; }\n"
        ".chart-wrap { background: #fff; border-radius: 10px; padding: 20px;"
        " margin-bottom: 20px; border: 0.5px solid #e0e0e0; }\n"
        ".filters { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 20px; }\n"
        ".filter-btn { font-size: 12px; padding: 5px 16px; border-radius: 20px;"
        " border: 1.5px solid #ccc; background: #fff; color: #555; cursor: pointer; }\n"
        ".filter-btn.active { border-color: #378ADD; background: #E6F1FB; color: #0C447C; }\n"
        "table { width: 100%; border-collapse: collapse; font-size: 12px; table-layout: fixed; }\n"
        "th { background: #f0f0f0; padding: 8px 12px; text-align: left; font-weight: 500;"
        " color: #555; border-bottom: 1px solid #e0e0e0; }\n"
        "td { padding: 7px 12px; border-bottom: 0.5px solid #eee;"
        " overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }\n"
        "tr:nth-child(even) { background: #fafafa; }\n"
        ".best-cell { color: #0F6E56; font-weight: 600; }\n"
        "a { color: #185FA5; text-decoration: none; }\n"
        ".legend { display: flex; gap: 16px; flex-wrap: wrap; margin-bottom: 10px;"
        " font-size: 12px; color: #666; }\n"
        ".legend-dot { width: 10px; height: 10px; border-radius: 2px;"
        " display: inline-block; margin-right: 4px; vertical-align: middle; }\n"
        ".table-toolbar { display: flex; gap: 12px; align-items: center; margin-bottom: 12px; }\n"
        ".search-input { padding: 6px 10px; border: 1px solid #ccc; border-radius: 6px;"
        " font-size: 12px; width: 240px; }\n"
        "th.sortable { cursor: pointer; user-select: none; }\n"
        "th.sortable:hover { background: #e8e8e8; }\n"
        "th.sortable .sort-arrow { font-size: 10px; opacity: 0.4; margin-left: 3px; }\n"
        "th.sortable.sort-asc .sort-arrow, th.sortable.sort-desc .sort-arrow { opacity: 1; color: #378ADD; }\n"
        ".deal-badge { display: inline-block; background: #FF6B35; color: #fff;"
        " font-size: 9px; font-weight: 700; padding: 1px 5px; border-radius: 3px;"
        " margin-left: 6px; vertical-align: middle; letter-spacing: 0.3px; }\n"
        ".promo-badge { display: inline-block; font-size: 9px; font-weight: 700; padding: 1px 5px;"
        " border-radius: 3px; margin-left: 6px; vertical-align: middle; cursor: help; }\n"
        ".promo-badge.real { background: #E6F4EA; color: #1E7B34; border: 0.5px solid #B7DFC2; }\n"
        ".promo-badge.fake { background: #EFEFEF; color: #666; border: 0.5px solid #DADADA; }\n"
        ".oos-badge { display: inline-block; background: #FFF0EE; color: #B23B3B;"
        " border: 0.5px solid #F5C7C7; font-size: 9px; font-weight: 700; padding: 1px 5px;"
        " border-radius: 3px; margin-left: 6px; vertical-align: middle; }\n"
        ".inactif-badge { display: inline-block; background: #EFEFEF; color: #777;"
        " border: 0.5px solid #DADADA; font-size: 9px; font-weight: 700; padding: 1px 5px;"
        " border-radius: 3px; margin-left: 6px; vertical-align: middle; }\n"
        "tr.row-inactif td { opacity: 0.55; }\n"
        ".toolbar-toggle { font-size: 11px; color: #666; display: flex; align-items: center;"
        " gap: 4px; cursor: pointer; user-select: none; }\n"
        ".trend-controls { display: flex; gap: 8px; align-items: center; flex-wrap: wrap;"
        " margin-bottom: 12px; }\n"
        ".trend-controls select { padding: 5px 8px; border: 1px solid #ccc; border-radius: 6px;"
        " font-size: 12px; max-width: 360px; }\n"
        # ── Range slider double-thumb pour la période de tendance ──────────
        ".trend-range-bar { display: flex; gap: 12px; align-items: center; flex-wrap: wrap;"
        " margin: 8px 0 12px; padding: 8px 10px; background: #f8f9fb; border-radius: 6px; }\n"
        ".trend-range-slider { position: relative; flex: 1; min-width: 220px; max-width: 480px;"
        " height: 28px; display: flex; align-items: center; }\n"
        ".trend-range-track { position: absolute; left: 0; right: 0; top: 50%; transform: translateY(-50%);"
        " height: 4px; background: #ddd; border-radius: 2px; }\n"
        ".trend-range-fill { position: absolute; top: 50%; transform: translateY(-50%);"
        " height: 4px; background: #378ADD; border-radius: 2px; pointer-events: none; }\n"
        ".trend-range-slider input[type=range] { position: absolute; left: 0; right: 0; top: 0; bottom: 0;"
        " width: 100%; margin: 0; background: none; pointer-events: none; -webkit-appearance: none;"
        " appearance: none; }\n"
        ".trend-range-slider input[type=range]::-webkit-slider-thumb { -webkit-appearance: none;"
        " appearance: none; width: 16px; height: 16px; border-radius: 50%; background: #fff;"
        " border: 2px solid #378ADD; cursor: pointer; pointer-events: auto; box-shadow: 0 1px 3px rgba(0,0,0,0.15); }\n"
        ".trend-range-slider input[type=range]::-moz-range-thumb { width: 16px; height: 16px;"
        " border-radius: 50%; background: #fff; border: 2px solid #378ADD; cursor: pointer;"
        " pointer-events: auto; box-shadow: 0 1px 3px rgba(0,0,0,0.15); }\n"
        ".trend-range-slider input[type=range]::-webkit-slider-runnable-track { background: transparent;"
        " border: none; }\n"
        ".trend-range-slider input[type=range]::-moz-range-track { background: transparent; border: none; }\n"
        ".filter-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap;"
        " margin-bottom: 10px; }\n"
        ".filter-row .flbl { font-size: 11px; color: #888; min-width: 110px;"
        " text-transform: uppercase; letter-spacing: 0.5px; }\n"
        ".filter-btn.sm { font-size: 11px; padding: 3px 10px; }\n"
        ".filter-btn.green.active { border-color: #1D9E75; background: #E5F6EE; color: #0F6E56; }\n"
        ".filter-btn.purple.active { border-color: #7F77DD; background: #EFEDFA; color: #4A40A8; }\n"
        ".filter-btn.amber.active { border-color: #C7892E; background: #FAF1DF; color: #7A5215; }\n"
        ".tag-chip { display: inline-block; font-size: 9px; padding: 1px 6px; border-radius: 8px;"
        " margin: 0 3px 0 0; vertical-align: middle; line-height: 14px; }\n"
        ".tag-chip.sweet { background: #FFF1F1; color: #B23B3B; border: 0.5px solid #F5C7C7; }\n"
        ".tag-chip.sweet.none { background: #ECF8F2; color: #1D7150; border-color: #C5E5D6; }\n"
        ".tag-chip.whey { background: #EEF3FB; color: #2A5C9C; border: 0.5px solid #C8D8EE; }\n"
        ".tag-chip.lbl { background: #FAF6E3; color: #7A5215; border: 0.5px solid #E8DDA8; }\n"
        ".missing-pill { display: inline-block; background: #FFF6E0; color: #92580A;"
        " border: 0.5px solid #F0DAA0; font-size: 9px; padding: 1px 6px; border-radius: 8px;"
        " margin-left: 4px; vertical-align: middle; }\n"
        ".edit-btn { background: none; border: 0; cursor: pointer; opacity: 0.4;"
        " font-size: 13px; padding: 0 4px; vertical-align: middle; }\n"
        ".edit-btn:hover { opacity: 1; }\n"
        ".note-line { color: #666; font-style: italic; font-size: 11px; margin-top: 2px;"
        " white-space: normal; }\n"
        ".export-bar { display: flex; gap: 12px; align-items: center; margin-bottom: 14px;"
        " padding: 8px 12px; background: #fff; border: 0.5px dashed #d0d0d0;"
        " border-radius: 8px; flex-wrap: wrap; }\n"
        ".export-bar button { font-size: 12px; padding: 5px 12px; border-radius: 6px;"
        " border: 1px solid #378ADD; background: #fff; color: #185FA5; cursor: pointer; }\n"
        ".export-bar button:hover { background: #E6F1FB; }\n"
        ".export-bar button:disabled { color: #aaa; border-color: #ddd; cursor: default;"
        " background: #fafafa; }\n"
        ".modal-backdrop { position: fixed; inset: 0; background: rgba(0,0,0,0.35);"
        " display: none; align-items: center; justify-content: center; z-index: 1000; }\n"
        ".modal-backdrop.open { display: flex; }\n"
        ".modal { background: #fff; border-radius: 10px; padding: 22px 24px; width: 480px;"
        " max-width: 92vw; box-shadow: 0 10px 40px rgba(0,0,0,0.2); }\n"
        ".modal h3 { font-size: 14px; margin-bottom: 4px; }\n"
        ".modal .pname { font-size: 12px; color: #888; margin-bottom: 14px; }\n"
        ".modal label { display: block; font-size: 11px; color: #666;"
        " text-transform: uppercase; letter-spacing: 0.5px; margin: 12px 0 4px; }\n"
        ".modal input, .modal textarea { width: 100%; padding: 7px 9px; font-size: 12px;"
        " border: 1px solid #ccc; border-radius: 6px; font-family: inherit; }\n"
        ".modal textarea { resize: vertical; min-height: 70px; }\n"
        ".modal .auto-block { background: #fafafa; border: 0.5px solid #eee;"
        " border-radius: 6px; padding: 8px 10px; font-size: 11px; color: #666; }\n"
        ".modal .actions { display: flex; gap: 8px; justify-content: flex-end;"
        " margin-top: 16px; }\n"
        ".modal .actions .primary { background: #378ADD; color: #fff; border-color: #378ADD; }\n"
        ".modal .actions .primary:hover { background: #2974C2; }\n"
        ".modal .actions .danger { color: #B23B3B; border-color: #E5BABA; }\n"
        ".modal .actions button { font-size: 12px; padding: 6px 14px; border-radius: 6px;"
        " border: 1px solid #ccc; background: #fff; cursor: pointer; }\n"
        # ── Mobile : le tableau défile horizontalement au lieu d'écraser ses
        # colonnes, les onglets défilent, les cartes passent sur 2 colonnes.
        ".table-scroll { overflow-x: auto; -webkit-overflow-scrolling: touch; }\n"
        "@media (max-width: 700px) {\n"
        "  body { padding: 12px; }\n"
        "  h1 { font-size: 17px; }\n"
        "  .chart-wrap { padding: 12px; }\n"
        "  .type-tabs { overflow-x: auto; }\n"
        "  .type-tabs button { padding: 10px 12px; white-space: nowrap; }\n"
        "  .card { min-width: calc(50% - 6px); padding: 12px 14px; }\n"
        "  .card-value { font-size: 18px; }\n"
        "  .filter-row .flbl { min-width: 100%; }\n"
        "  .table-toolbar { flex-wrap: wrap; }\n"
        "  .search-input { width: 100%; }\n"
        "  .trend-controls select { max-width: 100%; }\n"
        "  #detailTable { min-width: 1040px; }\n"
        "}\n"
        f"{theme.CSS}</style>\n"
        "</head>\n"
        f"<body class='dashboard'>{theme.NAV}\n"
        "<nav class='topnav'>"
        f"<a href='{COMPARATIF_DOCS}'>← Comparatif des sites</a>"
        f"<a href='__RECO_HREF__'>Recommandations {cfg.brand}</a>"
        + (f"<a href='{cfg.other_dashboard_docs}'>Suivi {cfg.other_brand} →</a>" if cfg.other_brand else "")
        + "</nav>\n"
        f"<h1>{cfg.brand} — suivi des prix nutrition sportive</h1>\n"
        f"<p class='sub'>Dernière mise à jour : {today_str} &nbsp;·&nbsp; "
        f"{len(all_products)} produits &nbsp;·&nbsp; {len(dates)} jour(s) de données</p>\n"
        "<div class='type-tabs' id='typeTabs'></div>\n"
        "<div class='cards' id='metricCards'></div>\n"
        "<div class='filter-row' id='catRow'><span class='flbl'>Catégorie</span>"
        "<span id='categoryFilters' style='display:flex;gap:8px;flex-wrap:wrap;'></span></div>\n"
        "<div class='filter-row'><span class='flbl'>Taille</span>"
        "<span id='filters' style='display:flex;gap:8px;flex-wrap:wrap;'></span></div>\n"
        "<div class='filter-row whey-only'><span class='flbl'>Édulcorants</span>"
        "<span id='sweetFilters' style='display:flex;gap:8px;flex-wrap:wrap;'></span></div>\n"
        "<div class='filter-row whey-only'><span class='flbl'>Type protéine</span>"
        "<span id='wheyFilters' style='display:flex;gap:8px;flex-wrap:wrap;'></span></div>\n"
        "<div class='filter-row' id='typeTagRow' style='display:none;'>"
        "<span class='flbl' id='typeTagLabel'>Type</span>"
        "<span id='typeTagFilters' style='display:flex;gap:8px;flex-wrap:wrap;'></span></div>\n"
        "<div class='filter-row' id='labelFiltersRow' style='display:none;'>"
        "<span class='flbl'>Labels persos</span>"
        "<span id='labelFilters' style='display:flex;gap:8px;flex-wrap:wrap;'></span></div>\n"
        "<div class='export-bar'>\n"
        "  <span style='font-size:12px;color:#666;'>"
        "📝 <span id='editStatus'>0 modifs locales</span></span>\n"
        "  <button id='exportBtn' onclick='exportTags()'>📥 Exporter tags.json</button>\n"
        "  <button onclick='clearLocalEdits()' style='border-color:#E5BABA;color:#B23B3B;'>"
        "Annuler les modifs locales</button>\n"
        "  <span id='missingCount' style='font-size:11px;color:#92580A;margin-left:auto;'></span>\n"
        "</div>\n"
        # Classements horizontaux (top RANK_TOP du filtre courant). L'ancien
        # graphique « Coût pour 30 g » a été retiré : c'est €/kg protéine × 0,03,
        # donc exactement le même classement (la colonne reste dans le tableau).
        "<div class='whey-only'>\n"
        "<div class='chart-wrap'>\n"
        "  <div class='section-title'>Classement : prix du kilo de protéine pure</div>\n"
        "  <p class='chart-note'>Les 15 meilleures offres du filtre courant. Survole une barre pour le détail.</p>\n"
        "  <div class='legend' id='legendPxkgProt'></div>\n"
        "  <div style='position:relative;height:300px;'><canvas id='chartPxkgProt'></canvas></div>\n"
        "</div>\n"
        "</div>\n"
        "<div class='chart-wrap' id='primaryChartWrap'>\n"
        "  <div class='section-title' id='primaryChartTitle'>Classement : prix au kilo de produit</div>\n"
        "  <div class='legend' id='legendPxkg'></div>\n"
        "  <div style='position:relative;height:300px;'><canvas id='chartPxkg'></canvas></div>\n"
        "</div>\n"
        "<div class='chart-wrap'>\n"
        "  <div class='section-title' id='trendChartTitle'>Évolution dans le temps (€/kg protéine)</div>\n"
        "  <div class='trend-controls'>\n"
        "    <select id='trendAddSelect' style='flex:1;min-width:0;max-width:340px;'></select>\n"
        "    <button id='trendAddBtn' onclick='addTrendItem()'"
        " style='padding:5px 12px;border:1px solid #378ADD;background:#fff;color:#185FA5;"
        "border-radius:6px;font-size:12px;cursor:pointer;white-space:nowrap;'>+ Ajouter</button>\n"
        "    <button onclick='addAllDeals()' title='Sélectionne automatiquement toutes les courbes flaguées DEAL (max 8)'"
        " style='padding:5px 12px;border:1px solid #FF6B35;background:#fff;color:#FF6B35;"
        "border-radius:6px;font-size:12px;cursor:pointer;white-space:nowrap;font-weight:600;'>🔥 Tous les DEALs</button>\n"
        "    <button onclick='addAllFiltered()' title='Ajoute tous les produits actuellement filtrés (max 8)'"
        " style='padding:5px 12px;border:1px solid #378ADD;background:#fff;color:#185FA5;"
        "border-radius:6px;font-size:12px;cursor:pointer;white-space:nowrap;font-weight:600;'>＋ Tous filtrés</button>\n"
        "    <button onclick='clearTrendItems()'"
        " style='padding:5px 12px;border:1px solid #ccc;background:#fff;color:#666;"
        "border-radius:6px;font-size:12px;cursor:pointer;'>Tout effacer</button>\n"
        "  </div>\n"
        "  <div id='trendSelected' style='display:flex;gap:6px;flex-wrap:wrap;"
        "min-height:24px;margin-top:8px;margin-bottom:4px;'></div>\n"
        # ── Période rapide + range slider double-thumb ─────────────────────
        "  <div class='trend-range-bar'>\n"
        "    <span class='flbl' style='min-width:auto'>Période</span>\n"
        "    <span id='trendRangeChips' style='display:flex;gap:6px;flex-wrap:wrap;'></span>\n"
        "    <div class='trend-range-slider' id='trendSliderWrap'>\n"
        "      <div class='trend-range-track'></div>\n"
        "      <div class='trend-range-fill' id='trendSliderFill'></div>\n"
        "      <input type='range' id='trendSliderMin' min='0' max='0' value='0' step='1'>\n"
        "      <input type='range' id='trendSliderMax' min='0' max='0' value='0' step='1'>\n"
        "    </div>\n"
        "    <span id='trendRangeLabel' style='font-size:11px;color:#666;white-space:nowrap;'></span>\n"
        "  </div>\n"
        "  <div style='position:relative;height:280px;'><canvas id='chartTrend'></canvas></div>\n"
        "</div>\n"
        "<div class='chart-wrap' id='trendPriceWrap'>\n"
        "  <div class='section-title'>Évolution dans le temps (Prix)</div>\n"
        "  <div style='position:relative;height:280px;'><canvas id='chartTrendPrice'></canvas></div>\n"
        "</div>\n"
        "<div class='chart-wrap'>\n"
        "  <div class='section-title'>Données complètes</div>\n"
        "  <div class='table-toolbar'>\n"
        "    <input id='searchInput' class='search-input' type='text' placeholder='Rechercher un produit...'>\n"
        "    <label class='toolbar-toggle' title='Un produit inactif n&apos;a plus été vu au scraping depuis plus de "
        f"{STALE_SIZE_DAYS} jours (retiré du catalogue, taille ou nom changé). Il disparaît définitivement après {INACTIVE_DROP_DAYS} jours.'>"
        "<input type='checkbox' id='showInactifs'> Afficher les inactifs</label>\n"
        "    <span id='rowCount' style='font-size:11px;color:#888'></span>\n"
        "  </div>\n"
        "  <div class='table-scroll'><table id='detailTable'><thead id='tableHead'></thead>"
        "<tbody id='tableBody'></tbody></table></div>\n"
        "</div>\n"
        # ── Modal d'édition tags / note ─────────────────────────────────────
        "<div class='modal-backdrop' id='editModal' onclick='if(event.target.id===\"editModal\")closeEditModal()'>\n"
        "  <div class='modal'>\n"
        "    <h3>Tags &amp; note du produit</h3>\n"
        "    <div class='pname' id='modalProduit'></div>\n"
        "    <div class='auto-block' id='modalAuto'></div>\n"
        "    <label>Labels persos (séparés par virgule)</label>\n"
        "    <input id='modalLabels' type='text' placeholder='ex: favori, à tester, best-deal-pro'>\n"
        "    <label>Note libre</label>\n"
        "    <textarea id='modalNote' placeholder='Goût, observations, …'></textarea>\n"
        "    <div class='actions'>\n"
        "      <button class='danger' onclick='resetProductEdit()'>Réinitialiser</button>\n"
        "      <button onclick='closeEditModal()'>Annuler</button>\n"
        "      <button class='primary' onclick='saveEdit()'>Enregistrer</button>\n"
        "    </div>\n"
        "  </div>\n"
        "</div>\n"
        f"<script>\nconst RAW = {data_json};\n"
        f"const HISTORY = {history_json};\n"
        f"const PROMO_EVENTS = {json.dumps(events, ensure_ascii=False)};\n"
        f"const PROMO_TIE = {PROMO_TIE_PCT};\n"
        f"const SWEETENER_LABELS = {json.dumps(SWEETENER_LABELS, ensure_ascii=False)};\n"
        f"const WHEY_TYPE_LABELS = {json.dumps(WHEY_TYPE_LABELS, ensure_ascii=False)};\n"
        f"const OMEGA3_TYPE_LABELS = {json.dumps(OMEGA3_TYPE_LABELS, ensure_ascii=False)};\n"
        f"const CREATINE_TYPE_LABELS = {json.dumps(CREATINE_TYPE_LABELS, ensure_ascii=False)};\n"
        "const TYPE_TAB_LABEL = { whey:'Whey & protéines', omega3:'Oméga-3', creatine:'Créatine', global:'Global' };\n"
        "const TYPE_BADGE_LABEL = { whey:'Whey', omega3:'Oméga-3', creatine:'Créatine' };\n"
        "// Colonnes du tableau par type de produit\n"
        "const TAB_COLS = {\n"
        "  whey: [\n"
        "    {k:'produit',l:'Produit',w:'26%',wide:true},\n"
        "    {k:'taille',l:'Taille',w:'7%'},\n"
        "    {k:'prix',l:'Prix',w:'7%',num:true,d:2},\n"
        "    {k:'prot',l:'%Prot',w:'6%',num:true,fmt:'pct'},\n"
        "    {k:'pxkgProt',l:'€/kg prot',w:'11%',num:true,d:2,best:true},\n"
        "    {k:'cout30',l:'€/30g prot',w:'11%',num:true,d:3,best:true},\n"
        "    {k:'cout3leu',l:'€/3g leu',w:'11%',num:true,d:3,best:true,title:'Coût pour 3g de leucine (seuil anabolique)'},\n"
        "    {k:'pxkg',l:'€/kg',w:'8%',num:true,d:2},\n"
        "    {k:'cout',l:'€/portion',w:'8%',num:true,d:2},\n"
        "    {k:'date',l:'Date',w:'5%',num:true,fmt:'date'},\n"
        "  ],\n"
        "  omega3: [\n"
        "    {k:'produit',l:'Produit',w:'30%',wide:true},\n"
        "    {k:'taille',l:'Format',w:'10%'},\n"
        "    {k:'prix',l:'Prix',w:'8%',num:true,d:2},\n"
        "    {k:'epa',l:'EPA mg/cap',w:'10%',num:true,fmt:'int'},\n"
        "    {k:'dha',l:'DHA mg/cap',w:'10%',num:true,fmt:'int'},\n"
        "    {k:'coutGOmega',l:'€/g EPA+DHA',w:'14%',num:true,d:3,best:true},\n"
        "    {k:'gEpaDhaPack',l:'g EPA+DHA / pack',w:'12%',num:true,d:1,suf:' g',title:'Quantité totale d\\'EPA+DHA dans le pack (capsules × (EPA+DHA mg/cap) / 1000)'},\n"
        "    {k:'date',l:'Date',w:'8%',num:true,fmt:'date'},\n"
        "  ],\n"
        "  creatine: [\n"
        "    {k:'produit',l:'Produit',w:'40%',wide:true},\n"
        "    {k:'taille',l:'Taille',w:'10%'},\n"
        "    {k:'prix',l:'Prix',w:'10%',num:true,d:2},\n"
        "    {k:'creaDose',l:'g/dose',w:'10%',num:true,fmt:'int'},\n"
        "    {k:'coutKgCrea',l:'€/kg de poudre',w:'15%',num:true,d:2,best:true},\n"
        "    {k:'pxkg',l:'€/kg',w:'10%',num:true,d:2},\n"
        "    {k:'date',l:'Date',w:'10%',num:true,fmt:'date'},\n"
        "  ],\n"
        "  global: [\n"
        "    {k:'produit',l:'Produit',w:'28%',wide:true},\n"
        "    {k:'type',l:'Type',w:'9%',fmt:'typeBadge'},\n"
        "    {k:'taille',l:'Taille',w:'9%'},\n"
        "    {k:'prix',l:'Prix',w:'8%',num:true,d:2},\n"
        "    {k:'pxkg',l:'€/kg',w:'9%',num:true,d:2},\n"
        "    {k:'pxkgProt',l:'€/kg prot',w:'10%',num:true,d:2,title:'Whey uniquement'},\n"
        "    {k:'coutGOmega',l:'€/g E+D',w:'10%',num:true,d:3,title:'Oméga-3 uniquement'},\n"
        "    {k:'coutKgCrea',l:'€/kg créa',w:'9%',num:true,d:2,title:'Créatine uniquement'},\n"
        "    {k:'date',l:'Date',w:'8%',num:true,fmt:'date'},\n"
        "  ],\n"
        "};\n"
        "// Métrique principale par tab : sort key par défaut + chart key + label\n"
        "const TAB_PRIMARY = {\n"
        "  whey:     {sort:'pxkgProt', key:'pxkg',       label:'Classement : prix au kilo de produit'},\n"
        "  omega3:   {sort:'coutGOmega', key:'coutGOmega', label:'Classement : prix du gramme d\\'EPA+DHA'},\n"
        "  creatine: {sort:'coutKgCrea', key:'coutKgCrea', label:'Classement : prix du kilo de créatine'},\n"
        "  global:   {sort:'produit',   key:'prix',        label:'Prix nominal (€)'},\n"
        "};\n"
        "// Métrique utilisée pour le graphique de tendance par tab.\n"
        "//   trendKey  : champ lu dans HISTORY[].points[]\n"
        "//   trendDecs : nombre de décimales\n"
        "//   trendUnit : suffixe d'axe / tooltip\n"
        "//   trendTitle: titre affiché au-dessus du chart\n"
        "const TREND_META = {\n"
        "  whey:     {key:'pxkgProt',   decs:2, unit:' €', title:'Évolution dans le temps (€/kg protéine)'},\n"
        "  omega3:   {key:'coutGOmega', decs:3, unit:' €', title:'Évolution dans le temps (€/g EPA+DHA)'},\n"
        "  creatine: {key:'coutKgCrea', decs:2, unit:' €', title:'Évolution dans le temps (€/kg de poudre)'},\n"
        "  global:   {key:'prix',       decs:2, unit:' €', title:'Évolution dans le temps (prix nominal)'},\n"
        "};\n"
        "const COLORS = {'500g':'#378ADD','750g':'#1D9E75','2Kg':'#7F77DD','Unique':'#D85A30'};\n"
        "const TREND_COLORS = ['#714cc7','#128461','#cf4d29','#F5A623','#7F77DD','#00BCD4','#FF6B35','#8BC34A'];\n"
        "const CAT_ORDER = ['Whey','Aliments enrichis','Autres'];\n"
        "// Catégories whey uniquement (Oméga-3 / Créatine ne doivent PAS apparaître\n"
        "// dans le filtre Catégorie qui n'est visible que sur le tab whey).\n"
        "const CATEGORIES = CAT_ORDER.filter(c=>RAW.some(r=>(r.type||'whey')==='whey' && r.categorie===c));\n"
        "const PRODUCTS = [...new Set(RAW.map(r=>r.produit))];\n"
        "// Les libellés de taille varient d'un produit à l'autre (« 2Kg », « 2kg »,\n"
        "// « 2 Kg », « 1000g ») : on filtre sur une forme normalisée.\n"
        "function sizeNorm(s){ s=String(s||'').replace(/[\\s\\u202f\\u00a0]+/g,'').toLowerCase(); return s==='1000g'?'1kg':s; }\n"
        "function sizeOrder(s){\n"
        "  const m=s.match(/^(\\d+(?:[.,]\\d+)?)(kg|g)\\b/);\n"
        "  if(m){const v=parseFloat(m[1].replace(',','.'));return m[2]==='kg'?v*1000:v;}\n"
        "  const n=parseInt(s,10); return isNaN(n)?1e9:n;\n"
        "}\n"
        "const SIZE_LABEL = {};\n"
        "RAW.forEach(r=>{ const k=sizeNorm(r.taille); if(!SIZE_LABEL[k]) SIZE_LABEL[k]=String(r.taille).replace(/\\u202f/g,' '); });\n"
        "// Tailles proposées = celles qui existent pour l'onglet + la catégorie + le\n"
        "// statut actif courants (sinon un clic peut vider le tableau).\n"
        "function tabSizes(){\n"
        "  let rows = currentTab==='global' ? RAW : RAW.filter(r=>(r.type||'whey')===currentTab);\n"
        "  if(currentTab==='whey' && currentCategory!=='all') rows = rows.filter(r=>r.categorie===currentCategory);\n"
        "  return [...new Set(rows.filter(r=>showInactifs||r.actif!==false).map(r=>sizeNorm(r.taille)))]\n"
        "    .sort((a,b)=>sizeOrder(a)-sizeOrder(b));\n"
        "}\n"
        "const SWEETENERS = Object.keys(SWEETENER_LABELS).filter(k=>RAW.some(r=>(r.sweeteners||[]).includes(k)));\n"
        "const WHEY_TYPES = Object.keys(WHEY_TYPE_LABELS).filter(k=>RAW.some(r=>(r.wheyTypes||[]).includes(k)));\n"
        "const STORAGE_KEY = 'hsn_tracker_local_tags_v1';\n"
        "// Tags chargés depuis tags.json (server-side) + localStorage (édits locaux)\n"
        "const SERVER_TAGS = {};\n"
        "RAW.forEach(r=>{ if(r.labels && r.labels.length || (r.note||'').length){ SERVER_TAGS[r.produit] = {labels:[...r.labels], note:r.note}; }});\n"
        "function loadLocalTags(){ try { return JSON.parse(localStorage.getItem(STORAGE_KEY)||'{}'); } catch(e){ return {}; } }\n"
        "function saveLocalTags(t){ localStorage.setItem(STORAGE_KEY, JSON.stringify(t)); }\n"
        "let LOCAL_TAGS = loadLocalTags();\n"
        "function effectiveTags(produit){\n"
        "  const local = LOCAL_TAGS[produit];\n"
        "  if(local) return local;\n"
        "  return SERVER_TAGS[produit] || {labels:[], note:''};\n"
        "}\n"
        "let currentSize = 'all';\n"
        "let currentCategory = 'Whey';\n"
        "let currentTab = 'whey';\n"
        "let selectedSweeteners = new Set();\n"
        "let selectedWheyTypes = new Set();\n"
        "let selectedLabels = new Set();\n"
        "let selectedTypeTags = new Set();\n"
        "let swLogic = 'OR', wtLogic = 'OR', lblLogic = 'OR', ttLogic = 'OR';\n"
        "let searchQuery = '';\n"
        "let showInactifs = false;\n"
        "let sortKey = 'pxkgProt', sortAsc = true;\n"
        "let chartPxkgProt, chartPxkg, chartTrend, chartTrendPrice;\n"
        "let selectedTrendIndices = [];\n"
        # ── État de la fenêtre temporelle du chart de tendance ─────────────
        "// trendRangeMode : 'all' | '7d' | '30d' | '90d' | '1y' | 'custom'\n"
        "// Quand un chip est cliqué → calcule la fenêtre depuis aujourd'hui et la pousse dans le slider.\n"
        "// Quand le slider est draggé → bascule en 'custom' (les chips se désactivent).\n"
        "let trendRangeMode = 'all';\n"
        "let trendSliderIdxMin = 0, trendSliderIdxMax = 0;\n"
        "// Toutes les dates connues (union, croissant) — calculée depuis HISTORY car RAW\n"
        "// ne contient que le dernier snapshot par variant (pas l'historique complet).\n"
        "const TREND_ALL_DATES = [...new Set(HISTORY.flatMap(h=>h.points.map(p=>p.date)).filter(Boolean))].sort();\n"
        "const TREND_RANGE_PRESETS = [\n"
        "  {k:'7d',  l:'7j',  days:7},\n"
        "  {k:'30d', l:'30j', days:30},\n"
        "  {k:'90d', l:'90j', days:90},\n"
        "  {k:'1y',  l:'1A',  days:365},\n"
        "  {k:'all', l:'Tout',days:null},\n"
        "];\n"
        "let modalCurrent = null;\n"
        "function fmt(v,d=2,suf=' €'){return v!=null?Number(v).toLocaleString('fr-FR',{minimumFractionDigits:d,maximumFractionDigits:d})+suf:'—';}\n"
        "function matchesGroup(values, selected, mode){\n"
        "  if(!selected.size) return true;\n"
        "  if(mode==='AND'){ for(const t of selected) if(!values.includes(t)) return false; return true; }\n"
        "  for(const t of selected) if(values.includes(t)) return true;\n"
        "  return false;\n"
        "}\n"
        "function getFiltered(){\n"
        "  let f = currentTab==='global' ? RAW.slice() : RAW.filter(r => (r.type||'whey') === currentTab);\n"
        "  if(!showInactifs){f=f.filter(r=>r.actif!==false);}\n"
        "  if(currentTab==='whey' && currentCategory!=='all'){f=f.filter(r=>r.categorie===currentCategory);}\n"
        "  if(currentSize!=='all'){f=f.filter(r=>sizeNorm(r.taille)===currentSize);}\n"
        "  if(currentTab==='whey'){\n"
        "    f = f.filter(r => matchesGroup(r.sweeteners||[], selectedSweeteners, swLogic));\n"
        "    f = f.filter(r => matchesGroup(r.wheyTypes||[], selectedWheyTypes, wtLogic));\n"
        "  } else if(currentTab==='omega3' || currentTab==='creatine'){\n"
        "    f = f.filter(r => matchesGroup(r.typeTags||[], selectedTypeTags, ttLogic));\n"
        "  }\n"
        "  f = f.filter(r => matchesGroup(effectiveTags(r.produit).labels||[], selectedLabels, lblLogic));\n"
        "  if(searchQuery){const q=searchQuery.toLowerCase();f=f.filter(r=>r.produit.toLowerCase().includes(q)||(effectiveTags(r.produit).note||'').toLowerCase().includes(q));}\n"
        "  return f;\n"
        "}\n"
        "function shortName(p){return p.length>32?p.slice(0,30)+'…':p;}\n"
        "function getFilteredProducts(){return [...new Set(getFiltered().map(r=>r.produit))];}\n"
        "const RANK_TOP = 15;\n"
        "const RANK_COLORS = {best:'#1D9E75', deal:'#FF6B35', base:'#9074d6', oos:'#C9CDD3'};\n"
        "function rankData(key){\n"
        "  const rows=getFiltered().filter(r=>r[key]!=null).sort((a,b)=>a[key]-b[key]).slice(0,RANK_TOP);\n"
        "  const best=rows.find(r=>(r.en_stock!==false||r.limited)); // la meilleure offre ACHETABLE\n"
        "  return {\n"
        "    // Sur mobile l'axe des libellés mange la largeur : noms plus courts.\n"
        "    labels: rows.map(r=>{const n=innerWidth<600?14:30;const p=r.produit;return (p.length>n?p.slice(0,n-1)+'…':p)+' · '+r.taille;}),\n"
        "    datasets:[{data:rows.map(r=>r[key]), rows, borderRadius:4, maxBarThickness:18,\n"
        "      backgroundColor:rows.map(r=>(r.en_stock===false&&!r.limited)?RANK_COLORS.oos:r===best?RANK_COLORS.best:r.isDeal?RANK_COLORS.deal:RANK_COLORS.base)}]\n"
        "  };\n"
        "}\n"
        "const COPTS=(d=2)=>({\n"
        "  indexAxis:'y', responsive:true, maintainAspectRatio:false,\n"
        "  plugins:{legend:{display:false},tooltip:{callbacks:{\n"
        "    title:items=>{const r=items[0].dataset.rows[items[0].dataIndex];return r.produit+' — '+r.taille;},\n"
        "    label:ctx=>{const r=ctx.dataset.rows[ctx.dataIndex];\n"
        "      return fmt(ctx.parsed.x,d)+' · prix '+fmt(r.prix)+(r.isDeal?' · 🔥 DEAL':'')+((r.en_stock===false&&!r.limited)?' · rupture':'');}}}},\n"
        "  scales:{x:{grid:{color:'rgba(0,0,0,0.06)'},ticks:{font:{size:11},callback:v=>fmt(v,d)},beginAtZero:true},\n"
        "          y:{grid:{display:false},ticks:{font:{size:11},autoSkip:false}}}\n"
        "});\n"
        "// Hauteur proportionnelle au nombre de barres : 3 résultats ne doivent pas\n"
        "// occuper autant de place que 15.\n"
        "function fitChart(c){ c.canvas.parentNode.style.height=Math.max(90, c.data.labels.length*26+40)+'px'; }\n"
        "function buildLegend(id){\n"
        "  document.getElementById(id).innerHTML=[['best','Meilleure offre'],['deal','DEAL (−5 % sous sa moyenne)'],['base','Autres'],['oos','Rupture']]\n"
        "    .map(([k,l])=>`<span><span class='legend-dot' style='background:${RANK_COLORS[k]}'></span>${l}</span>`).join('');\n"
        "}\n"
        "function initCharts(){\n"
        "  chartPxkgProt=new Chart(document.getElementById('chartPxkgProt'),{type:'bar',data:rankData('pxkgProt'),options:COPTS(2)});\n"
        "  chartPxkg=new Chart(document.getElementById('chartPxkg'),{type:'bar',data:rankData('pxkg'),options:COPTS(2)});\n"
        "  buildLegend('legendPxkgProt');buildLegend('legendPxkg');\n"
        "  fitChart(chartPxkgProt);fitChart(chartPxkg);\n"
        "}\n"
        "function updateCharts(){\n"
        "  const prim=TAB_PRIMARY[currentTab]||TAB_PRIMARY.whey;\n"
        "  if(currentTab==='whey'){ chartPxkgProt.data=rankData('pxkgProt'); chartPxkgProt.update(); fitChart(chartPxkgProt); }\n"
        "  document.getElementById('primaryChartTitle').textContent=prim.label;\n"
        "  chartPxkg.data=rankData(prim.key); chartPxkg.options=COPTS(currentTab==='omega3'?3:2);\n"
        "  chartPxkg.update(); fitChart(chartPxkg);\n"
        "}\n"
        "function buildCategoryFilters(){\n"
        "  const cats=['all',...CATEGORIES];\n"
        "  document.getElementById('categoryFilters').innerHTML=cats.map(c=>`<button class='filter-btn ${c===currentCategory?\"active\":\"\"}' onclick='filterCategory(\"${c}\")'>${c==='all'?'Toutes catégories':c}</button>`).join('');\n"
        "}\n"
        "function filterCategory(c){currentCategory=c;"
        "if(currentSize!=='all'&&!tabSizes().includes(currentSize))currentSize='all';"
        "buildCategoryFilters();buildFilters();updateCharts();updateTable();"
        "buildTrendSelect();autoTrend();}\n"
        "function compareValues(a,b,k){\n"
        "  const av=a[k], bv=b[k];\n"
        "  if(av==null && bv==null) return 0;\n"
        "  if(av==null) return 1;\n"
        "  if(bv==null) return -1;\n"
        "  if(typeof av === 'number' && typeof bv === 'number') return av-bv;\n"
        "  return String(av).localeCompare(String(bv));\n"
        "}\n"
        "function escapeHtml(s){return String(s||'').replace(/[&<>\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',\"'\":'&#39;'}[c]));}\n"
        "function typeTagLabel(t){\n"
        "  return OMEGA3_TYPE_LABELS[t] || CREATINE_TYPE_LABELS[t] || t;\n"
        "}\n"
        "function renderChips(r){\n"
        "  const parts=[];\n"
        "  for(const t of (r.sweeteners||[])){\n"
        "    const cls=t==='sans_edulcorant'?'sweet none':'sweet';\n"
        "    parts.push(`<span class='tag-chip ${cls}'>${SWEETENER_LABELS[t]||t}</span>`);\n"
        "  }\n"
        "  for(const t of (r.wheyTypes||[])){\n"
        "    parts.push(`<span class='tag-chip whey'>${WHEY_TYPE_LABELS[t]||t}</span>`);\n"
        "  }\n"
        "  for(const t of (r.typeTags||[])){\n"
        "    parts.push(`<span class='tag-chip whey'>${escapeHtml(typeTagLabel(t))}</span>`);\n"
        "  }\n"
        "  const eff=effectiveTags(r.produit);\n"
        "  for(const lb of (eff.labels||[])){\n"
        "    parts.push(`<span class='tag-chip lbl'>${escapeHtml(lb)}</span>`);\n"
        "  }\n"
        "  return parts.join('');\n"
        "}\n"
        "function isMissingInfo(r){\n"
        "  // Manque de classification : pas d'ingrédients OU ni édulcorant ni type protéine détecté\n"
        "  if(!r.hasIngredients) return true;\n"
        "  return (!(r.sweeteners||[]).length) && (!(r.wheyTypes||[]).length);\n"
        "}\n"
        "function fmtCell(col, v){\n"
        "  if(v==null||v==='') return '—';\n"
        "  if(col.fmt==='pct') return Number(v).toFixed(0)+'%';\n"
        "  if(col.fmt==='int') return Number(v).toFixed(0);\n"
        "  if(col.fmt==='date') return v;\n"
        "  if(col.fmt==='typeBadge'){\n"
        "    const lbl = TYPE_BADGE_LABEL[v] || v;\n"
        "    const styles = {\n"
        "      whey:    'background:#EEF3FB;color:#2A5C9C;border:0.5px solid #C8D8EE',\n"
        "      omega3:  'background:#FFF6E0;color:#92580A;border:0.5px solid #F0DAA0',\n"
        "      creatine:'background:#EFEDFA;color:#4A40A8;border:0.5px solid #D4CEEA',\n"
        "    };\n"
        "    const st = styles[v] || 'background:#eee;color:#666;border:0.5px solid #ccc';\n"
        "    return `<span class='tag-chip' style='${st};font-size:10px;'>${escapeHtml(lbl)}</span>`;\n"
        "  }\n"
        "  if(col.num){\n"
        "    const suf = col.suf!=null ? col.suf : ' €';\n"
        "    return fmt(v,col.d!=null?col.d:2,suf);\n"
        "  }\n"
        "  return String(v);\n"
        "}\n"
        "function renderTableHead(){\n"
        "  const cols=TAB_COLS[currentTab]||TAB_COLS.whey;\n"
        "  const html='<tr>'+cols.map(c=>{\n"
        "    const align=c.num?';text-align:right':'';\n"
        "    const t=c.title?` title='${escapeHtml(c.title)}'`:'';\n"
        "    return `<th class='sortable' data-key='${c.k}'${t} style='width:${c.w||\"auto\"}${align}'>${escapeHtml(c.l)}<span class='sort-arrow'>↕</span></th>`;\n"
        "  }).join('')+'</tr>';\n"
        "  document.getElementById('tableHead').innerHTML=html;\n"
        "  setupSort();\n"
        "  updateSortHeaders();\n"
        "}\n"
        "function updateTable(){\n"
        "  const cols=TAB_COLS[currentTab]||TAB_COLS.whey;\n"
        "  let f=getFiltered();\n"
        "  f=[...f].sort((a,b)=>{const c=compareValues(a,b,sortKey);return sortAsc?c:-c;});\n"
        "  // Calcule les meilleures valeurs (min) pour les colonnes avec best:true\n"
        "  const bestVals={};\n"
        "  for(const c of cols){ if(c.best){\n"
        "    const vals=f.filter(r=>r[c.k]!=null).map(r=>r[c.k]);\n"
        "    if(vals.length) bestVals[c.k]=Math.min(...vals);\n"
        "  }}\n"
        "  document.getElementById('rowCount').textContent=`${f.length} ligne(s)`;\n"
        "  if(f.length===0){\n"
        "    const colspan = cols.length;\n"
        "    const tabRows = RAW.filter(r=>(r.type||'whey')===currentTab);\n"
        "    const msg = tabRows.length===0\n"
        "      ? `Aucune donnée pour <b>${TYPE_TAB_LABEL[currentTab]}</b> dans l'historique.<br>Lance <code>python hsn_tracker.py</code> pour scraper ${currentTab==='omega3'?'les oméga-3':currentTab==='creatine'?'les créatines':'les whey'}.`\n"
        "      : `Aucun produit ne correspond aux filtres actuels.`;\n"
        "    document.getElementById('tableBody').innerHTML = `<tr><td colspan='${colspan}' style='padding:30px;text-align:center;color:#888;font-size:13px'>${msg}</td></tr>`;\n"
        "    return;\n"
        "  }\n"
        "  document.getElementById('tableBody').innerHTML=f.map(r=>{\n"
        "    const dealBadge = r.isDeal ? `<span class='deal-badge' title='Sous la moyenne historique de plus de 5%'>🔥 DEAL</span>` : '';\n"
        "    const promoBadge = promoBadgeHtml(r);\n"
        "    const missing = (currentTab==='whey' && isMissingInfo(r)) ? `<span class='missing-pill' title='Pas (ou peu) d&apos;info détectée — clic ✏️ pour annoter'>❓ à classer</span>` : '';\n"
        "    const oosBadge = r.limited ? `<span class='oos-badge' style='background:#ffe5bd;color:#823b08'>Vente limitée · 12 h</span>` : r.en_stock === false ? `<span class='oos-badge' title='Rupture de stock détectée au dernier scraping'>⚠️ Rupture</span>` : '';\n"
        "    const inactifBadge = r.actif === false ? `<span class='inactif-badge' title='Plus vu au scraping depuis ${r.joursAbsent} jour(s) — sans doute retiré du catalogue. Prix affiché = dernier connu.'>💤 Inactif</span>` : '';\n"
        "    const eff = effectiveTags(r.produit);\n"
        "    const noteLine = eff.note ? `<div class='note-line'>📝 ${escapeHtml(eff.note)}</div>` : '';\n"
        "    const editBtn = `<button class='edit-btn' title='Éditer tags &amp; note' onclick='openEditModal(${escapeHtml(JSON.stringify(r.produit))})'>✏️</button>`;\n"
        "    const cells = cols.map(c=>{\n"
        "      if(c.k==='produit'){\n"
        "        return `<td title='${escapeHtml(r.produit)}' style='white-space:normal;overflow:visible;'><a href='${r.url}' target='_blank'>${escapeHtml(r.produit)}</a>${editBtn}${dealBadge}${promoBadge}${missing}${oosBadge}${inactifBadge}<div style='margin-top:3px;white-space:normal;'>${renderChips(r)}</div>${noteLine}</td>`;\n"
        "      }\n"
        "      const align = c.num ? 'text-align:right' : '';\n"
        "      const isBest = c.best && bestVals[c.k]!=null && r[c.k]===bestVals[c.k];\n"
        "      const cls = isBest ? 'best-cell' : '';\n"
        "      const dateStyle = c.fmt==='date' ? ';font-size:11px;color:#888' : '';\n"
        "      return `<td class='${cls}' style='${align}${dateStyle}'>${fmtCell(c, r[c.k])}</td>`;\n"
        "    }).join('');\n"
        "    return `<tr class='${r.actif===false?'row-inactif':''}'>${cells}</tr>`;\n"
        "  }).join('');\n"
        "  // Indicateur global \"à classer\" (whey uniquement)\n"
        "  if(currentTab==='whey'){\n"
        "    const missCount = RAW.filter(r=>(r.type||'whey')==='whey').filter(isMissingInfo).map(r=>r.produit);\n"
        "    const uniqMiss = [...new Set(missCount)].length;\n"
        "    document.getElementById('missingCount').textContent = uniqMiss>0 ? `❓ ${uniqMiss} produit(s) à classer` : '';\n"
        "  } else {\n"
        "    document.getElementById('missingCount').textContent = '';\n"
        "  }\n"
        "}\n"
        "function updateSortHeaders(){\n"
        "  document.querySelectorAll('th.sortable').forEach(th=>{\n"
        "    th.classList.remove('sort-asc','sort-desc');\n"
        "    if(th.dataset.key===sortKey){th.classList.add(sortAsc?'sort-asc':'sort-desc');\n"
        "      th.querySelector('.sort-arrow').textContent=sortAsc?'↑':'↓';}\n"
        "    else{th.querySelector('.sort-arrow').textContent='↕';}\n"
        "  });\n"
        "}\n"
        "function setupSort(){\n"
        "  document.querySelectorAll('th.sortable').forEach(th=>{\n"
        "    th.addEventListener('click',()=>{\n"
        "      const k=th.dataset.key;\n"
        "      if(sortKey===k){sortAsc=!sortAsc;}else{sortKey=k;sortAsc=true;}\n"
        "      updateSortHeaders();updateTable();\n"
        "    });\n"
        "  });\n"
        "}\n"
        "function setupSearch(){\n"
        "  document.getElementById('searchInput').addEventListener('input',e=>{\n"
        "    searchQuery=e.target.value.trim();updateTable();\n"
        "  });\n"
        "  document.getElementById('showInactifs').addEventListener('change',e=>{\n"
        "    showInactifs=e.target.checked;buildFilters();updateCharts();updateTable();buildTrendSelect();\n"
        "  });\n"
        "}\n"
        "function buildTrendSelect(){\n"
        "  const sel=document.getElementById('trendAddSelect');\n"
        "  // Filtre les courbes : sur global → toutes, sur whey/oméga/créatine → uniquement\n"
        "  // les produits du tab. La catégorie ne s'applique que sur le tab whey.\n"
        "  const filtered=HISTORY.map((h,i)=>({h,i})).filter(x=>{\n"
        "    if(currentTab!=='global' && x.h.type && x.h.type!==currentTab) return false;\n"
        "    if(currentTab==='whey' && currentCategory!=='all' && x.h.categorie!==currentCategory) return false;\n"
        "    if(currentSize!=='all' && sizeNorm(x.h.taille)!==currentSize) return false;\n"
        "    return true;\n"
        "  });\n"
        "  sel.innerHTML=filtered.map(({h,i})=>`<option value='${i}'>${h.produit} — ${h.taille} (${h.points.length} pts)</option>`).join('');\n"
        "  if(filtered.length===0){sel.innerHTML='<option>Pas assez de données (besoin de 2+ jours)</option>';}\n"
        "}\n"
        "function addAllDeals(){\n"
        "  // Sélectionne les courbes des produits flagués DEAL pour le tab courant\n"
        "  // (limitées à 8 — la limite globale du chart de tendance).\n"
        "  const dealKeys = new Set();\n"
        "  RAW.forEach(r=>{\n"
        "    if(!r.isDeal) return;\n"
        "    if(currentTab!=='global' && (r.type||'whey')!==currentTab) return;\n"
        "    if(currentTab==='whey' && currentCategory!=='all' && r.categorie!==currentCategory) return;\n"
        "    if(currentSize!=='all' && sizeNorm(r.taille)!==currentSize) return;\n"
        "    dealKeys.add(r.produit + '|' + r.taille);\n"
        "  });\n"
        "  const indices = [];\n"
        "  HISTORY.forEach((h,i)=>{\n"
        "    if(dealKeys.has(h.produit + '|' + h.taille)) indices.push(i);\n"
        "  });\n"
        "  selectedTrendIndices = indices.slice(0, 8);\n"
        "  renderTrendChips(); buildTrendChart();\n"
        "}\n"
        "function addAllFiltered(){\n"
        "  // Ajoute toutes les courbes correspondant aux filtres courants (tab/cat/taille/édulcorants/labels/recherche).\n"
        "  // Cap à 8 séries — la limite globale du chart de tendance.\n"
        "  const filteredKeys = new Set(getFiltered().map(r => r.produit + '|' + r.taille));\n"
        "  const indices = [];\n"
        "  HISTORY.forEach((h,i)=>{\n"
        "    if(filteredKeys.has(h.produit + '|' + h.taille)) indices.push(i);\n"
        "  });\n"
        "  selectedTrendIndices = indices.slice(0, 8);\n"
        "  renderTrendChips(); buildTrendChart();\n"
        "}\n"
        "function addTrendItem(){\n"
        "  const idx=parseInt(document.getElementById('trendAddSelect').value);\n"
        "  if(isNaN(idx)||selectedTrendIndices.length>=8) return;\n"
        "  if(!selectedTrendIndices.includes(idx)){\n"
        "    selectedTrendIndices.push(idx);\n"
        "    renderTrendChips();\n"
        "    buildTrendChart();\n"
        "  }\n"
        "}\n"
        "function removeTrendItem(idx){\n"
        "  selectedTrendIndices=selectedTrendIndices.filter(i=>i!==idx);\n"
        "  renderTrendChips();\n"
        "  buildTrendChart();\n"
        "}\n"
        "// Présélection : les 3 meilleures offres de l'onglet, pour que les courbes ne\n"
        "// soient pas vides au chargement. Pas sur Global (le prix nominal mélange tout).\n"
        "function autoTrend(){\n"
        "  selectedTrendIndices=[];\n"
        "  if(currentTab!=='global'){\n"
        "    const key=(TREND_META[currentTab]||TREND_META.whey).key;\n"
        "    const rows=getFiltered().filter(r=>r[key]!=null&&(r.en_stock!==false||r.limited)).sort((a,b)=>a[key]-b[key]);\n"
        "    for(const r of rows){\n"
        "      const i=HISTORY.findIndex(h=>h.produit===r.produit&&h.taille===r.taille);\n"
        "      if(i>=0&&!selectedTrendIndices.includes(i)) selectedTrendIndices.push(i);\n"
        "      if(selectedTrendIndices.length>=3) break;\n"
        "    }\n"
        "  }\n"
        "  renderTrendChips(); buildTrendChart();\n"
        "}\n"
        "function clearTrendItems(){\n"
        "  selectedTrendIndices=[];\n"
        "  renderTrendChips();\n"
        "  buildTrendChart();\n"
        "}\n"
        "function renderTrendChips(){\n"
        "  const container=document.getElementById('trendSelected');\n"
        "  if(!selectedTrendIndices.length){\n"
        "    container.innerHTML=`<span style='font-size:11px;color:#aaa;align-self:center;'>"
        "Sélectionne un produit et clique « + Ajouter » pour tracer son évolution.</span>`;\n"
        "    document.getElementById('trendAddBtn').disabled=false;\n"
        "    return;\n"
        "  }\n"
        "  container.innerHTML=selectedTrendIndices.map((idx,i)=>{\n"
        "    const h=HISTORY[idx]; if(!h) return '';\n"
        "    const c=TREND_COLORS[i%TREND_COLORS.length];\n"
        "    return `<span style='display:inline-flex;align-items:center;gap:4px;background:#fff;"
        "border:1.5px solid ${c};color:#333;border-radius:12px;padding:2px 8px 2px 6px;"
        "font-size:11px;'>`\n"
        "      + `<span style='width:8px;height:8px;border-radius:50%;background:${c};"
        "display:inline-block;flex-shrink:0;'></span>`\n"
        "      + `${escapeHtml(h.produit.slice(0,28))} — ${escapeHtml(h.taille)}`\n"
        "      + `<button onclick='removeTrendItem(${idx})' style='background:none;border:0;"
        "cursor:pointer;color:#999;font-size:14px;padding:0 0 0 4px;line-height:1;'>×</button>`\n"
        "      + `</span>`;\n"
        "  }).join('');\n"
        "  document.getElementById('trendAddBtn').disabled=selectedTrendIndices.length>=8;\n"
        "}\n"
        # ── Fenêtre temporelle : chips période + range slider double-thumb ─
        "function buildTrendRangeChips(){\n"
        "  const el = document.getElementById('trendRangeChips');\n"
        "  if(!el) return;\n"
        "  el.innerHTML = TREND_RANGE_PRESETS.map(p=>\n"
        "    `<button class='filter-btn sm ${trendRangeMode===p.k?\"active\":\"\"}'"
        " onclick='setTrendRange(\"${p.k}\")'>${p.l}</button>`\n"
        "  ).join('') + `<button class='filter-btn sm' style='${trendRangeMode===\"custom\"?\"border-color:#378ADD;background:#E6F1FB;color:#0C447C\":\"opacity:0.6\"}'"
        " onclick='setTrendRange(\"all\")' title='Reset au range complet'>${trendRangeMode==='custom'?'Custom':'⟲'}</button>`;\n"
        "}\n"
        "function initTrendSlider(){\n"
        "  const n = TREND_ALL_DATES.length;\n"
        "  const sMin = document.getElementById('trendSliderMin');\n"
        "  const sMax = document.getElementById('trendSliderMax');\n"
        "  if(!sMin || !sMax) return;\n"
        "  const maxIdx = Math.max(0, n - 1);\n"
        "  sMin.max = maxIdx; sMax.max = maxIdx;\n"
        "  // Si le state n'est pas encore initialisé, prend toute la fenêtre.\n"
        "  if(trendSliderIdxMax === 0 || trendSliderIdxMax > maxIdx){\n"
        "    trendSliderIdxMin = 0; trendSliderIdxMax = maxIdx;\n"
        "  }\n"
        "  sMin.value = trendSliderIdxMin; sMax.value = trendSliderIdxMax;\n"
        "  if(!sMin._wired){\n"
        "    sMin.addEventListener('input', onSliderInput);\n"
        "    sMax.addEventListener('input', onSliderInput);\n"
        "    sMin._wired = true; sMax._wired = true;\n"
        "  }\n"
        "  syncSliderUI();\n"
        "}\n"
        "function onSliderInput(){\n"
        "  const sMin = document.getElementById('trendSliderMin');\n"
        "  const sMax = document.getElementById('trendSliderMax');\n"
        "  let a = parseInt(sMin.value), b = parseInt(sMax.value);\n"
        "  // Garde au moins 1 jour d'écart : si on dépasse, on repousse l'autre thumb.\n"
        "  if(a > b){ if(this===sMin) sMax.value = a, b = a; else sMin.value = b, a = b; }\n"
        "  trendSliderIdxMin = a; trendSliderIdxMax = b;\n"
        "  trendRangeMode = 'custom';\n"
        "  buildTrendRangeChips();\n"
        "  syncSliderUI();\n"
        "  buildTrendChart();\n"
        "}\n"
        "function syncSliderUI(){\n"
        "  const n = TREND_ALL_DATES.length;\n"
        "  const fill = document.getElementById('trendSliderFill');\n"
        "  const lbl = document.getElementById('trendRangeLabel');\n"
        "  if(!fill || !lbl) return;\n"
        "  if(n <= 1){\n"
        "    fill.style.left='0%'; fill.style.right='0%';\n"
        "    lbl.textContent = TREND_ALL_DATES[0] || '—';\n"
        "    return;\n"
        "  }\n"
        "  const lo = (trendSliderIdxMin / (n-1)) * 100;\n"
        "  const hi = (trendSliderIdxMax / (n-1)) * 100;\n"
        "  fill.style.left = lo + '%';\n"
        "  fill.style.right = (100 - hi) + '%';\n"
        "  const d1 = TREND_ALL_DATES[trendSliderIdxMin] || '—';\n"
        "  const d2 = TREND_ALL_DATES[trendSliderIdxMax] || '—';\n"
        "  const span = trendSliderIdxMax - trendSliderIdxMin + 1;\n"
        "  lbl.textContent = `${d1} → ${d2} (${span} pt${span>1?'s':''})`;\n"
        "}\n"
        "function setTrendRange(modeKey){\n"
        "  trendRangeMode = modeKey;\n"
        "  const n = TREND_ALL_DATES.length;\n"
        "  if(n === 0){ buildTrendRangeChips(); return; }\n"
        "  const preset = TREND_RANGE_PRESETS.find(p=>p.k===modeKey);\n"
        "  if(!preset || preset.days === null){\n"
        "    // 'all' ou inconnu → toute la fenêtre\n"
        "    trendSliderIdxMin = 0;\n"
        "    trendSliderIdxMax = n - 1;\n"
        "  } else {\n"
        "    // Calcule le 1er index dont la date est >= (last - days)\n"
        "    const last = TREND_ALL_DATES[n-1];\n"
        "    const cutoff = new Date(last);\n"
        "    cutoff.setDate(cutoff.getDate() - preset.days);\n"
        "    const cutoffStr = cutoff.toISOString().slice(0,10);\n"
        "    let firstIdx = TREND_ALL_DATES.findIndex(d => d >= cutoffStr);\n"
        "    if(firstIdx < 0) firstIdx = 0;\n"
        "    trendSliderIdxMin = firstIdx;\n"
        "    trendSliderIdxMax = n - 1;\n"
        "  }\n"
        "  initTrendSlider();\n"
        "  buildTrendRangeChips();\n"
        "  buildTrendChart();\n"
        "}\n"
        "// ── Temps forts promo (PROMO_EVENTS, côté Python) ──\n"
        "function promoAt(d){ return PROMO_EVENTS.find(e=>d>=e.start&&d<=e.end); }\n"
        "function promoBadgeHtml(r){\n"
        "  // Prix pendant l'événement vs plus bas des 30 jours qui le précèdent.\n"
        "  const p=r.promo; if(!p) return '';\n"
        "  const pct=Math.round(Math.abs(p.pct));\n"
        "  const ctx=`${p.event} : ${fmt(r.prix,2)}, plus bas des 30 jours précédents : ${fmt(p.ref,2)}`;\n"
        "  if(p.real) return `<span class='promo-badge real' title='${escapeHtml(ctx)} (vraie baisse)'>✓ −${pct} % vs 30 j</span>`;\n"
        "  const why = p.pct>=PROMO_TIE ? `${pct} % plus cher` : 'même prix';\n"
        "  return `<span class='promo-badge fake' title='${escapeHtml(ctx)} (${why})'>⚠ pas mieux qu&apos;avant</span>`;\n"
        "}\n"
        "// Bande colorée sous les courbes pendant chaque événement. Les courbes sont en\n"
        "// escalier 'before' : le prix du jour d est tracé entre d-1 et d, donc la bande\n"
        "// part du point qui précède le 1er jour pour coller aux prix de l'événement.\n"
        "const promoBandPlugin={id:'promoBand',beforeDatasetsDraw(chart){\n"
        "  const labels=chart.data.labels||[]; if(!labels.length||!PROMO_EVENTS.length) return;\n"
        "  const x=chart.scales.x, a=chart.chartArea, c=chart.ctx;\n"
        "  PROMO_EVENTS.forEach(ev=>{\n"
        "    const i0=labels.findIndex(d=>d>=ev.start);\n"
        "    let i1=-1; for(let i=labels.length-1;i>=0;i--){ if(labels[i]<=ev.end){i1=i;break;} }\n"
        "    if(i0<0||i1<i0) return;\n"
        "    const left=x.getPixelForValue(Math.max(0,i0-1)), right=x.getPixelForValue(i1);\n"
        "    const w=Math.max(right-left,4);\n"
        "    c.save();\n"
        "    c.fillStyle='rgba(255,107,53,0.12)'; c.fillRect(left,a.top,w,a.bottom-a.top);\n"
        "    c.strokeStyle='rgba(255,107,53,0.45)'; c.setLineDash([3,3]); c.lineWidth=1;\n"
        "    c.beginPath(); c.moveTo(left,a.top); c.lineTo(left,a.bottom); c.moveTo(left+w,a.top); c.lineTo(left+w,a.bottom); c.stroke();\n"
        "    c.fillStyle='#C2410C'; c.font='600 11px system-ui,sans-serif'; c.textAlign='center'; c.textBaseline='top';\n"
        "    // Libellé centré sur la bande mais gardé dans le graphique (bande étroite au bord droit pendant l'événement).\n"
        "    const tw=c.measureText(ev.name).width/2+3;\n"
        "    c.fillText(ev.name, Math.min(Math.max(left+w/2, a.left+tw), a.right-tw), a.top+4);\n"
        "    c.restore();\n"
        "  });\n"
        "}};\n"
        "function promoTooltipTitle(items){ const d=items[0]&&items[0].label; const e=d&&promoAt(d); return e?`${d} · ${e.name}`:d; }\n"
        "function getTrendDateWindow(){\n"
        "  // Renvoie [dateMin, dateMax] (strings ISO) selon le state courant.\n"
        "  const n = TREND_ALL_DATES.length;\n"
        "  if(n === 0) return [null, null];\n"
        "  const lo = Math.max(0, Math.min(trendSliderIdxMin, n-1));\n"
        "  const hi = Math.max(0, Math.min(trendSliderIdxMax, n-1));\n"
        "  return [TREND_ALL_DATES[lo], TREND_ALL_DATES[hi]];\n"
        "}\n"
        "function buildTrendChart(){\n"
        "  if(chartTrend){chartTrend.destroy(); chartTrend=null;}\n"
        "  if(!selectedTrendIndices.length){\n"
        "    chartTrend=new Chart(document.getElementById('chartTrend'),{\n"
        "      type:'line',data:{labels:[],datasets:[]},\n"
        "      options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}}}\n"
        "    });\n"
        "    buildTrendPriceChart();\n"
        "    return;\n"
        "  }\n"
        "  const meta = TREND_META[currentTab] || TREND_META.whey;\n"
        "  const trendKey = meta.key, decs = meta.decs, unit = meta.unit;\n"
        "  const [winLo, winHi] = getTrendDateWindow();\n"
        "  // Dates de l'ensemble des courbes sélectionnées, restreintes à la fenêtre courante.\n"
        "  const allDates=[...new Set(selectedTrendIndices.flatMap(idx=>(HISTORY[idx]||{points:[]}).points.map(p=>p.date)))]\n"
        "    .filter(d => (!winLo || d >= winLo) && (!winHi || d <= winHi))\n"
        "    .sort();\n"
        "  const datasets=selectedTrendIndices.map((idx,i)=>{\n"
        "    const h=HISTORY[idx]; if(!h) return null;\n"
        "    const color=TREND_COLORS[i%TREND_COLORS.length];\n"
        "    const dm={}; h.points.forEach(p=>{dm[p.date]=p[trendKey];});\n"
        "    return{label:`${h.produit.slice(0,24)} — ${h.taille}`,\n"
        "      data:allDates.map(d=>dm[d]??null),\n"
        "      borderColor:color,backgroundColor:color+'22',\n"
        "      stepped:'before',pointRadius:0,pointHoverRadius:5,borderWidth:2,fill:false,spanGaps:true};\n"
        "  }).filter(Boolean);\n"
        "  chartTrend=new Chart(document.getElementById('chartTrend'),{\n"
        "    type:'line',\n"
        "    data:{labels:allDates,datasets},plugins:[promoBandPlugin],\n"
        "    options:{responsive:true,maintainAspectRatio:false,\n"
        "      plugins:{legend:{display:datasets.length>1,position:'top',labels:{font:{size:11},"
        "boxWidth:12}},\n"
        "        tooltip:{callbacks:{title:promoTooltipTitle,label:ctx=>`${ctx.dataset.label}: ${ctx.parsed.y!=null?fmt(ctx.parsed.y,decs,unit):'N/A'}`}}},\n"
        "      scales:{x:{grid:{display:false},ticks:{font:{size:11},maxRotation:35}},\n"
        "        y:{grid:{color:'rgba(0,0,0,0.06)'},ticks:{font:{size:11},"
        "callback:v=>fmt(v,decs,unit)},beginAtZero:false,"
        "afterFit:(scale)=>{scale.width=78;}}}}\n"
        "  });\n"
        "  buildTrendPriceChart();\n"
        "}\n"
        "function buildTrendPriceChart(){\n"
        "  if(chartTrendPrice){chartTrendPrice.destroy(); chartTrendPrice=null;}\n"
        "  const canvas = document.getElementById('chartTrendPrice');\n"
        "  if(!canvas) return;\n"
        "  if(!selectedTrendIndices.length){\n"
        "    chartTrendPrice=new Chart(canvas,{\n"
        "      type:'line',data:{labels:[],datasets:[]},\n"
        "      options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}}}\n"
        "    });\n"
        "    return;\n"
        "  }\n"
        "  const [winLo, winHi] = getTrendDateWindow();\n"
        "  const allDates=[...new Set(selectedTrendIndices.flatMap(idx=>(HISTORY[idx]||{points:[]}).points.map(p=>p.date)))]\n"
        "    .filter(d => (!winLo || d >= winLo) && (!winHi || d <= winHi))\n"
        "    .sort();\n"
        "  const datasets=selectedTrendIndices.map((idx,i)=>{\n"
        "    const h=HISTORY[idx]; if(!h) return null;\n"
        "    const color=TREND_COLORS[i%TREND_COLORS.length];\n"
        "    const dm={}; h.points.forEach(p=>{dm[p.date]=p.prix;});\n"
        "    return{label:`${h.produit.slice(0,24)} — ${h.taille}`,\n"
        "      data:allDates.map(d=>dm[d]??null),\n"
        "      borderColor:color,backgroundColor:color+'22',\n"
        "      stepped:'before',pointRadius:0,pointHoverRadius:5,borderWidth:2,fill:false,spanGaps:true};\n"
        "  }).filter(Boolean);\n"
        "  chartTrendPrice=new Chart(canvas,{\n"
        "    type:'line',\n"
        "    data:{labels:allDates,datasets},plugins:[promoBandPlugin],\n"
        "    options:{responsive:true,maintainAspectRatio:false,\n"
        "      plugins:{legend:{display:datasets.length>1,position:'top',labels:{font:{size:11},"
        "boxWidth:12}},\n"
        "        tooltip:{callbacks:{title:promoTooltipTitle,label:ctx=>`${ctx.dataset.label}: ${ctx.parsed.y!=null?fmt(ctx.parsed.y,2):'N/A'}`}}},\n"
        "      scales:{x:{grid:{display:false},ticks:{font:{size:11},maxRotation:35}},\n"
        "        y:{grid:{color:'rgba(0,0,0,0.06)'},ticks:{font:{size:11},"
        "callback:v=>fmt(v,2)},beginAtZero:false,"
        "afterFit:(scale)=>{scale.width=78;}}}}\n"
        "  });\n"
        "}\n"
        "function setupTrend(){}\n"
        "function bestOf(rows, key){ const w=rows.filter(r=>r[key]!=null); return w.length?w.reduce((a,b)=>a[key]<b[key]?a:b):null; }\n"
        "function cardHtml(label,value,sub,best){\n"
        "  const cls = best?'card-value best':'card-value';\n"
        "  const subHtml = sub?`<div class='card-sub'>${escapeHtml(sub)}</div>`:'';\n"
        "  return `<div class='card'><div class='card-label'>${escapeHtml(label)}</div><div class='${cls}'>${value}</div>${subHtml}</div>`;\n"
        "}\n"
        "function buildMetrics(){\n"
        "  const tabRows = currentTab==='global' ? RAW.slice() : RAW.filter(r=>(r.type||'whey')===currentTab);\n"
        "  const prods=new Set(tabRows.map(r=>r.produit)).size;\n"
        "  const cards=[];\n"
        "  cards.push(`<div class='card'><div class='card-label'>${escapeHtml(TYPE_TAB_LABEL[currentTab]||'Produits')}</div><div class='card-value'>${prods}</div></div>`);\n"
        "  if(currentTab==='global'){\n"
        "    const dealCount = tabRows.filter(r=>r.isDeal).length;\n"
        "    const oosCount  = tabRows.filter(r=>(r.en_stock===false&&!r.limited)).length;\n"
        "    cards.push(`<div class='card'><div class='card-label'>🔥 DEALs en cours</div><div class='card-value' style='color:#FF6B35'>${dealCount}</div><div class='card-sub'>sous moyenne historique -5%</div></div>`);\n"
        "    if(oosCount>0) cards.push(`<div class='card'><div class='card-label'>⚠️ Ruptures</div><div class='card-value' style='color:#B23B3B'>${oosCount}</div><div class='card-sub'>listé mais indisponible</div></div>`);\n"
        "    const inactCount = RAW.filter(r=>r.actif===false).length;\n"
        "    if(inactCount>0) cards.push(`<div class='card'><div class='card-label'>💤 Inactifs</div><div class='card-value' style='color:#888'>${inactCount}</div><div class='card-sub'>plus vus au catalogue</div></div>`);\n"
        "    const bw=bestOf(tabRows.filter(r=>(r.type||'whey')==='whey'),'pxkgProt');\n"
        "    const bo=bestOf(tabRows.filter(r=>(r.type||'whey')==='omega3'),'coutGOmega');\n"
        "    const bcr=bestOf(tabRows.filter(r=>(r.type||'whey')==='creatine'),'coutKgCrea');\n"
        "    if(bw) cards.push(cardHtml('Top whey €/kg prot', fmt(bw.pxkgProt,2), bw.produit.slice(0,28), true));\n"
        "    if(bo) cards.push(cardHtml('Top oméga €/g E+D', fmt(bo.coutGOmega,3), bo.produit.slice(0,28), true));\n"
        "    if(bcr) cards.push(cardHtml('Top créatine €/kg', fmt(bcr.coutKgCrea,2), bcr.produit.slice(0,28), true));\n"
        "  } else if(currentTab==='whey'){\n"
        "    const bp=bestOf(tabRows,'pxkgProt'), bc=bestOf(tabRows,'cout30'), bl=bestOf(tabRows,'cout3leu'), bx=bestOf(tabRows,'pxkg');\n"
        "    if(bp) cards.push(cardHtml('Meilleur €/kg protéine', fmt(bp.pxkgProt,2), `${bp.produit.slice(0,28)} — ${bp.taille}`, true));\n"
        "    if(bc) cards.push(cardHtml('Meilleur 30g protéine', fmt(bc.cout30,3), `${bc.produit.slice(0,28)} — ${bc.taille}`, true));\n"
        "    if(bl) cards.push(cardHtml('Meilleur 3g leucine', fmt(bl.cout3leu,3), `${bl.produit.slice(0,28)} — ${bl.taille}`, true));\n"
        "    if(bx) cards.push(cardHtml('Meilleur €/kg produit', fmt(bx.pxkg,2), `${bx.produit.slice(0,28)} — ${bx.taille}`));\n"
        "  } else if(currentTab==='omega3'){\n"
        "    const bo=bestOf(tabRows,'coutGOmega'), bx=bestOf(tabRows,'pxkg');\n"
        "    if(bo) cards.push(cardHtml('Meilleur €/g EPA+DHA', fmt(bo.coutGOmega,3), `${bo.produit.slice(0,28)} — ${bo.taille}`, true));\n"
        "    else cards.push(cardHtml('€/g EPA+DHA', '— données manquantes —', 'Lance le scraper pour collecter EPA/DHA'));\n"
        "    if(bx) cards.push(cardHtml('Meilleur €/kg', fmt(bx.pxkg,2), `${bx.produit.slice(0,28)} — ${bx.taille}`));\n"
        "  } else if(currentTab==='creatine'){\n"
        "    const bc=bestOf(tabRows,'coutKgCrea'), bx=bestOf(tabRows,'pxkg');\n"
        "    if(bc) cards.push(cardHtml('Meilleur €/kg de poudre', fmt(bc.coutKgCrea,2), `${bc.produit.slice(0,28)} — ${bc.taille}`, true));\n"
        "    if(bx) cards.push(cardHtml('Meilleur €/kg', fmt(bx.pxkg,2), `${bx.produit.slice(0,28)} — ${bx.taille}`));\n"
        "  }\n"
        f"  cards.push(`<div class='card'><div class='card-label'>Mise à jour</div><div class='card-value' style='font-size:16px'>{today_str}</div></div>`);\n"
        "  document.getElementById('metricCards').innerHTML=cards.join('');\n"
        "}\n"
        # ── Type tabs (Whey / Oméga-3 / Créatine) ───────────────────────────
        "function tabCount(t){ return t==='global' ? RAW.length : RAW.filter(r=>(r.type||'whey')===t).length; }\n"
        "function buildTypeTabs(){\n"
        "  // Toujours afficher les 4 onglets ; un onglet vide est grisé + compteur (0)\n"
        "  const tabs = ['whey','omega3','creatine','global'];\n"
        "  document.getElementById('typeTabs').innerHTML = tabs.map(t=>{\n"
        "    const n = tabCount(t);\n"
        "    const dim = n===0 ? ' style=\"opacity:0.45\"' : '';\n"
        "    return `<button class='${t===currentTab?\"active\":\"\"}'${dim} onclick='setTab(\"${t}\")'>`\n"
        "         + `${TYPE_TAB_LABEL[t]||t} <span style='color:#aaa;font-size:11px'>(${n})</span></button>`;\n"
        "  }).join('');\n"
        "}\n"
        "function setTab(t){\n"
        "  if(t===currentTab) return;\n"
        "  currentTab=t;\n"
        "  // Reset des filtres spécifiques à un tab\n"
        "  selectedSweeteners.clear(); selectedWheyTypes.clear(); selectedTypeTags.clear();\n"
        "  currentSize='all'; currentCategory = (currentTab==='whey') ? (CATEGORIES[0]||'all') : 'all';\n"
        "  // Sort key par défaut du tab\n"
        "  sortKey = (TAB_PRIMARY[currentTab]||TAB_PRIMARY.whey).sort;\n"
        "  sortAsc = true;\n"
        "  applyTabUI();\n"
        "  buildTypeTabs(); buildCategoryFilters(); buildFilters();\n"
        "  buildSweetFilters(); buildWheyFilters(); buildTypeTagFilters(); buildLabelFilters();\n"
        "  renderTableHead();\n"
        "  buildMetrics();\n"
        "  updateCharts();\n"
        "  updateTable();\n"
        "  buildTrendSelect();\n"
        "  // Reset la fenêtre temporelle au changement de tab (Tout par défaut).\n"
        "  setTrendRange('all');\n"
        "  autoTrend();\n"
        "}\n"
        "function applyTabUI(){\n"
        "  // .whey-only éléments visibles uniquement sur le tab whey\n"
        "  document.querySelectorAll('.whey-only').forEach(el=>{\n"
        "    el.classList.toggle('tab-hidden', currentTab!=='whey');\n"
        "  });\n"
        "  // Sur le tab Global on cache aussi le chart bar principal (mélange whey/oméga/créatine pas pertinent).\n"
        "  document.getElementById('primaryChartWrap').classList.toggle('tab-hidden', currentTab==='global');\n"
        "  // Sur le tab Global, le chart de tendance principal montre déjà le prix nominal → on masque le doublon.\n"
        "  document.getElementById('trendPriceWrap').classList.toggle('tab-hidden', currentTab==='global');\n"
        "  // catRow visible uniquement sur whey (Whey/Aliments enrichis/Autres)\n"
        "  document.getElementById('catRow').classList.toggle('tab-hidden', currentTab!=='whey');\n"
        "  // typeTagRow visible uniquement sur omega3/creatine (pas global, pas whey)\n"
        "  const typeTagRow = document.getElementById('typeTagRow');\n"
        "  typeTagRow.style.display = (currentTab==='omega3'||currentTab==='creatine') ? 'flex' : 'none';\n"
        "  if(currentTab==='omega3') document.getElementById('typeTagLabel').textContent='Forme';\n"
        "  if(currentTab==='creatine') document.getElementById('typeTagLabel').textContent='Type';\n"
        "  // Met à jour le titre du chart de tendance selon le tab.\n"
        "  const meta = TREND_META[currentTab] || TREND_META.whey;\n"
        "  document.getElementById('trendChartTitle').textContent = meta.title;\n"
        "}\n"
        "function buildTypeTagFilters(){\n"
        "  if(currentTab==='whey'){ document.getElementById('typeTagFilters').innerHTML=''; return; }\n"
        "  const labelMap = currentTab==='omega3' ? OMEGA3_TYPE_LABELS : CREATINE_TYPE_LABELS;\n"
        "  const present = Object.keys(labelMap).filter(k=>RAW.some(r=>(r.type||'')===currentTab && (r.typeTags||[]).includes(k)));\n"
        "  const chips = present.map(t=>`<button class='filter-btn sm purple ${selectedTypeTags.has(t)?\"active\":\"\"}' onclick='toggleTypeTag(\"${t}\")'>${escapeHtml(labelMap[t])}</button>`).join('');\n"
        "  const lc = `<button class='filter-btn sm' style='border-color:#bbb;background:#f8f8f8;color:#666' onclick='toggleLogic(\"tt\")'>${ttLogic==='AND'?'ET':'OU'}</button>`;\n"
        "  document.getElementById('typeTagFilters').innerHTML = present.length ? (lc + chips) : `<span style='font-size:11px;color:#aaa'>aucun détecté — lance le scraper</span>`;\n"
        "}\n"
        "function toggleTypeTag(t){toggleSet(selectedTypeTags,t);buildTypeTagFilters();updateTable();updateCharts();}\n"
        "function buildFilters(){\n"
        "  document.getElementById('filters').innerHTML=['all',...tabSizes()].map(sz=>`\n"
        "    <button class='filter-btn sm ${sz===currentSize?\"active\":\"\"}'"
        " onclick='filterSize(\"${escapeHtml(sz)}\")'>${sz==='all'?'Toutes':escapeHtml(SIZE_LABEL[sz]||sz)}</button>`).join('');\n"
        "}\n"
        "function filterSize(sz){currentSize=sz;buildFilters();updateCharts();updateTable();buildTrendSelect();}\n"
        # ── Sweetener / whey-type / labels filters ─────────────────────────
        "function toggleSet(set,val){ if(set.has(val)) set.delete(val); else set.add(val); }\n"
        "function logicChip(group, mode){\n"
        "  return `<button class='filter-btn sm' style='border-color:#bbb;background:#f8f8f8;color:#666' "
        "title='Bascule ET / OU' onclick='toggleLogic(\"${group}\")'>"
        "${mode==='AND'?'ET':'OU'}</button>`;\n"
        "}\n"
        "function toggleLogic(group){\n"
        "  if(group==='sw') swLogic = swLogic==='OR'?'AND':'OR';\n"
        "  if(group==='wt') wtLogic = wtLogic==='OR'?'AND':'OR';\n"
        "  if(group==='lbl') lblLogic = lblLogic==='OR'?'AND':'OR';\n"
        "  if(group==='tt') ttLogic = ttLogic==='OR'?'AND':'OR';\n"
        "  buildSweetFilters(); buildWheyFilters(); buildTypeTagFilters(); buildLabelFilters();\n"
        "  updateTable(); updateCharts();\n"
        "}\n"
        "function buildSweetFilters(){\n"
        "  const chips = SWEETENERS.map(t=>`\n"
        "    <button class='filter-btn sm green ${selectedSweeteners.has(t)?\"active\":\"\"}'"
        " onclick='toggleSweet(\"${t}\")'>${SWEETENER_LABELS[t]||t}</button>`).join('');\n"
        "  document.getElementById('sweetFilters').innerHTML = chips ?\n"
        "    (logicChip('sw', swLogic) + chips) :\n"
        "    `<span style='font-size:11px;color:#aaa'>aucun détecté</span>`;\n"
        "}\n"
        "function toggleSweet(t){toggleSet(selectedSweeteners,t);buildSweetFilters();updateTable();updateCharts();}\n"
        "function buildWheyFilters(){\n"
        "  const chips = WHEY_TYPES.map(t=>`\n"
        "    <button class='filter-btn sm purple ${selectedWheyTypes.has(t)?\"active\":\"\"}'"
        " onclick='toggleWhey(\"${t}\")'>${WHEY_TYPE_LABELS[t]||t}</button>`).join('');\n"
        "  document.getElementById('wheyFilters').innerHTML = chips ?\n"
        "    (logicChip('wt', wtLogic) + chips) :\n"
        "    `<span style='font-size:11px;color:#aaa'>aucun détecté</span>`;\n"
        "}\n"
        "function toggleWhey(t){toggleSet(selectedWheyTypes,t);buildWheyFilters();updateTable();updateCharts();}\n"
        "function getAllLabels(){\n"
        "  const s=new Set();\n"
        "  for(const p of PRODUCTS){ for(const lb of (effectiveTags(p).labels||[])) s.add(lb); }\n"
        "  return [...s].sort();\n"
        "}\n"
        "function buildLabelFilters(){\n"
        "  const labels=getAllLabels();\n"
        "  const row=document.getElementById('labelFiltersRow');\n"
        "  if(!labels.length){ row.style.display='none'; selectedLabels.clear(); return; }\n"
        "  row.style.display='flex';\n"
        "  const chips = labels.map(t=>`\n"
        "    <button class='filter-btn sm amber ${selectedLabels.has(t)?\"active\":\"\"}'"
        " onclick='toggleLabel(${escapeHtml(JSON.stringify(t))})'>${escapeHtml(t)}</button>`).join('');\n"
        "  document.getElementById('labelFilters').innerHTML = labels.length>1 ? (logicChip('lbl', lblLogic) + chips) : chips;\n"
        "}\n"
        "function toggleLabel(t){toggleSet(selectedLabels,t);buildLabelFilters();updateTable();updateCharts();}\n"
        # ── Modal d'édition ─────────────────────────────────────────────────
        "function openEditModal(produit){\n"
        "  modalCurrent = produit;\n"
        "  const r = RAW.find(x=>x.produit===produit);\n"
        "  const eff = effectiveTags(produit);\n"
        "  document.getElementById('modalProduit').textContent = produit;\n"
        "  const sw = (r&&r.sweeteners||[]).map(t=>SWEETENER_LABELS[t]||t).join(', ') || '—';\n"
        "  const wt = (r&&r.wheyTypes||[]).map(t=>WHEY_TYPE_LABELS[t]||t).join(', ') || '—';\n"
        "  const ingr = r ? (r.ingredients||'').slice(0,180) : '';\n"
        "  document.getElementById('modalAuto').innerHTML =\n"
        "    `<b>Détecté auto :</b><br>· Édulcorants : ${sw}<br>· Type protéine : ${wt}<br>` +\n"
        "    (ingr ? `<br><span style='color:#999'>${escapeHtml(ingr)}${ingr.length>=180?'…':''}</span>` :\n"
        "     `<br><span style='color:#B23B3B'>⚠️ Aucun ingrédient capturé</span>`);\n"
        "  document.getElementById('modalLabels').value = (eff.labels||[]).join(', ');\n"
        "  document.getElementById('modalNote').value = eff.note || '';\n"
        "  document.getElementById('editModal').classList.add('open');\n"
        "}\n"
        "function closeEditModal(){ document.getElementById('editModal').classList.remove('open'); modalCurrent=null; }\n"
        "function saveEdit(){\n"
        "  if(!modalCurrent) return;\n"
        "  const labels = document.getElementById('modalLabels').value\n"
        "    .split(',').map(s=>s.trim()).filter(Boolean);\n"
        "  const note = document.getElementById('modalNote').value.trim();\n"
        "  const srv = SERVER_TAGS[modalCurrent];\n"
        "  const sameAsServer = srv && JSON.stringify(srv.labels||[])===JSON.stringify(labels) && (srv.note||'')===note;\n"
        "  const empty = !labels.length && !note;\n"
        "  if(empty && !srv){ delete LOCAL_TAGS[modalCurrent]; }\n"
        "  else if(sameAsServer){ delete LOCAL_TAGS[modalCurrent]; }\n"
        "  else { LOCAL_TAGS[modalCurrent] = {labels, note}; }\n"
        "  saveLocalTags(LOCAL_TAGS);\n"
        "  closeEditModal();\n"
        "  refreshAll();\n"
        "}\n"
        "function resetProductEdit(){\n"
        "  if(!modalCurrent) return;\n"
        "  if(!confirm('Réinitialiser tags & note de ce produit (revient à tags.json) ?')) return;\n"
        "  delete LOCAL_TAGS[modalCurrent];\n"
        "  saveLocalTags(LOCAL_TAGS);\n"
        "  closeEditModal();\n"
        "  refreshAll();\n"
        "}\n"
        "function refreshAll(){ updateEditStatus(); buildLabelFilters(); updateTable(); }\n"
        "function updateEditStatus(){\n"
        "  const n = Object.keys(LOCAL_TAGS).length;\n"
        "  document.getElementById('editStatus').textContent = `${n} modif${n>1?'s':''} locale${n>1?'s':''}`;\n"
        "  document.getElementById('exportBtn').disabled = false;\n"
        "}\n"
        "function buildExportPayload(){\n"
        "  // Fusion : SERVER_TAGS écrasés par LOCAL_TAGS\n"
        "  const merged = {};\n"
        "  for(const [k,v] of Object.entries(SERVER_TAGS)){\n"
        "    if((v.labels&&v.labels.length) || (v.note||'').length) merged[k] = {labels:[...(v.labels||[])], note:v.note||''};\n"
        "  }\n"
        "  for(const [k,v] of Object.entries(LOCAL_TAGS)){\n"
        "    if((v.labels&&v.labels.length) || (v.note||'').length) merged[k] = {labels:[...(v.labels||[])], note:v.note||''};\n"
        "    else delete merged[k];\n"
        "  }\n"
        "  return merged;\n"
        "}\n"
        "function exportTags(){\n"
        "  const payload = buildExportPayload();\n"
        "  const blob = new Blob([JSON.stringify(payload, null, 2)], {type:'application/json'});\n"
        "  const url = URL.createObjectURL(blob);\n"
        "  const a = document.createElement('a');\n"
        "  a.href = url; a.download = 'tags.json'; a.click();\n"
        "  setTimeout(()=>URL.revokeObjectURL(url), 1000);\n"
        "}\n"
        "function clearLocalEdits(){\n"
        "  const n = Object.keys(LOCAL_TAGS).length;\n"
        "  if(!n) return;\n"
        "  if(!confirm(`Supprimer ${n} modif(s) locale(s) ? Les valeurs reviendront à tags.json.`)) return;\n"
        "  LOCAL_TAGS = {};\n"
        "  saveLocalTags(LOCAL_TAGS);\n"
        "  refreshAll();\n"
        "}\n"
        "// Sort key initial : adapté au tab par défaut\n"
        "sortKey = (TAB_PRIMARY[currentTab]||TAB_PRIMARY.whey).sort;\n"
        "buildTypeTabs();applyTabUI();\n"
        "buildMetrics();buildCategoryFilters();buildFilters();\n"
        "buildSweetFilters();buildWheyFilters();buildTypeTagFilters();buildLabelFilters();\n"
        "initCharts();\n"
        "buildTrendSelect();renderTrendChips();\n"
        "buildTrendRangeChips();initTrendSlider();setTrendRange('all');autoTrend();\n"
        "renderTableHead();setupSearch();updateEditStatus();updateTable();\n"
        "</script>\n"
        "</body>\n"
        "</html>\n"
    )

    # Toutes les pages vivent dans docs/ (servi par GitHub Pages). Les liens entre
    # elles sont relatifs, donc ouvrir docs/dashboard.html en local marche aussi —
    # pas besoin d'une copie racine (l'ancien doublon whey_dashboard.html a été
    # supprimé : deux fichiers identiques à régénérer et à committer chaque jour).
    docs_dir = DOCS_DIR
    docs_dir.mkdir(exist_ok=True)
    pages_path = docs_dir / cfg.dashboard_docs
    pages_path.write_text(html.replace("__RECO_HREF__", cfg.reco_docs), encoding="utf-8")
    print(f"Dashboard : {pages_path}")

    # Page vitrine grand public (recommandations) — réutilise les mêmes rows.
    generate_recommendations(rows, cfg)


# ── Page de recommandations (vitrine grand public) ────────────────────────────
# Page HTML autonome et soignée, pensée pour des visiteurs lambda (pas le tableau
# technique). Elle met en avant les meilleurs rapports qualité-prix par catégorie,
# les bons plans du moment, et explique comment bien choisir. Générée depuis le
# même dernier snapshot que le dashboard.

def _esc(s):
    return (str(s if s is not None else "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
            .replace("'", "&#39;"))  # les attributs générés sont entre apostrophes


def _reco_fmt_eur(v, d=2):
    if v is None:
        return "—"
    try:
        return f"{float(v):.{d}f}".replace(".", ",") + " €"
    except (TypeError, ValueError):
        return "—"


# Métadonnées d'affichage par catégorie (couleur, métrique vedette, unité).
RECO_KIND = {
    "whey":     {"label": "Whey & protéines", "accent": "#2563eb", "soft": "#e8f1fd",
                 "metric": "pxkgProt", "unit": "/ kg de protéine", "d": 2, "icon": "💪",
                 "unit_long": "prix du kilo de protéine réellement contenue"},
    "omega3":   {"label": "Oméga-3", "accent": "#e8920a", "soft": "#fdf3e0",
                 "metric": "coutGOmega", "unit": "/ g d'EPA+DHA", "d": 3, "icon": "🐟",
                 "unit_long": "prix du gramme d'EPA+DHA réellement présent"},
    "creatine": {"label": "Créatine", "accent": "#7c5cdb", "soft": "#efeafb",
                 "metric": "coutKgCrea", "unit": "/ kg", "d": 2, "icon": "⚡",
                 "unit_long": "prix du kilo de poudre de créatine"},
}


def _omega_cap_mg(name: str) -> float:
    """Poids total d'une capsule en mg, lu dans le nom (« … 1000mg »). Défaut 1000."""
    m = re.search(r'(\d+)\s*mg', name or '', re.IGNORECASE)
    return float(m.group(1)) if m else 1000.0


def _whey_tier(whey_types: list) -> str:
    """Gamme protéine — Vegan / Supérieure (CFM·Native) / Basique / Autre.

    « Supérieure » est réservé à un procédé d'extraction réellement premium :
    isolat CFM (microfiltration à froid) ou protéine native. Hydrolysat et
    caséine sont en Basique (choix produit validé) : une caséine micellaire
    reste une caséine standard, pas une protéine haut de gamme."""
    if "vegetal" in whey_types:
        return "vegan"
    if "isolat_cfm" in whey_types or "native" in whey_types:
        return "superieure"
    if ("isolat" in whey_types or "concentre" in whey_types
            or "hydrolysat" in whey_types or "caseine" in whey_types):
        return "basique"
    return "autre"


_WHEY_TYPE_SHORT = {
    "isolat_cfm": "CFM", "native": "Native", "hydrolysat": "Hydrolysat",
    "isolat": "Isolat", "concentre": "Concentré", "caseine": "Caséine",
    "vegetal": "Végétal", "mix": "Mix", "enzyme": "Enzymes",
}
_WHEY_TIER_LABEL = {"vegan": "Végétale", "superieure": "Supérieure", "basique": "Basique", "autre": "Autre"}


def _reco_badges(it: dict) -> list:
    """Liste de [label, classe-couleur] affichée sous chaque produit."""
    out, t = [], it["type"]
    if t == "whey":
        tl = _WHEY_TIER_LABEL.get(it.get("wheyTier"))
        if tl and tl != "Autre":
            out.append([tl, "tier"])
        seen = set()
        for wt in it.get("wheyTypes", []):
            short = _WHEY_TYPE_SHORT.get(wt)
            if short and short not in seen:
                out.append([short, "blue"])
                seen.add(short)
        if it.get("sansEdulcorant"):
            out.append(["Sans édulcorant", "green"])
    elif t == "omega3":
        if it.get("concentration") is not None:
            out.append([f"{round(it['concentration'] * 100)}% EPA+DHA", "amber"])
        if it.get("tg"):
            out.append(["Forme TG", "blue"])
        if it.get("ifos"):
            out.append(["Mention IFOS", "purple"])
    elif t == "creatine":
        for ct in it.get("typeTags", []):
            out.append([CREATINE_TYPE_LABELS.get(ct, ct), "purple"])
    return out


def _recommendation_data(rows: list) -> list:
    """Renvoie les lignes du dernier snapshot par (produit, taille) avec métriques,
    tags détectés et flag deal. Mirroir simplifié de la logique de generate_dashboard
    (latest + deal) — gardé indépendant pour ne pas risquer de casser le dashboard."""
    from collections import defaultdict
    history_by_key = defaultdict(list)
    latest = {}
    for r in rows:
        size = str(r.get("Taille", ""))
        if not size or "Pack" in size or "Monodose" in size:
            continue
        if r.get("Prix (€)") is None and r.get("Prix/kg (€)") is None:
            continue
        key = (str(r.get("Produit", "")), size)
        rdate = str(r.get("Date", ""))
        history_by_key[key].append({"date": rdate, "pxkgProt": r.get("Prix/kg protéine (€)")})
        if key not in latest or rdate >= str(latest[key].get("Date", "")):
            latest[key] = r

    activity = _activity_status(latest)
    # Le recommandeur ne propose QUE des produits actifs : conseiller une réf qui
    # a disparu du catalogue il y a une semaine n'a aucun intérêt pour un visiteur
    # (contrairement au dashboard, où l'historique reste consultable 30 jours).
    for key, st in activity.items():
        if not st["actif"]:
            latest.pop(key, None)

    deal = {}
    for key, hist in history_by_key.items():
        hist.sort(key=lambda x: x["date"])
        last_d = hist[-1]["date"] if hist else None
        prev = [h["pxkgProt"] for h in hist if h["date"] != last_d and h["pxkgProt"] is not None]
        avg = (sum(prev) / len(prev)) if prev else None
        cur = hist[-1]["pxkgProt"] if hist and hist[-1]["pxkgProt"] is not None else None
        deal[key] = bool(avg and cur and cur < avg * 0.95)

    items = []
    for (prod, size), r in latest.items():
        url = str(r.get("URL", ""))
        ptype = str(r.get("Type produit") or _detect_product_type(url))
        ingr = r.get("Ingrédients") or ""
        if ptype == "whey":
            sweeteners = _detect_sweeteners(ingr, prod)
            whey_types = _product_whey_types(ingr, prod, url)
            type_tags = []
        elif ptype == "omega3":
            sweeteners, whey_types = [], []
            type_tags = _detect_omega3_tags(prod, ingr)
        elif ptype == "creatine":
            sweeteners, whey_types = [], []
            type_tags = _detect_creatine_tags(prod, ingr)
        else:
            sweeteners, whey_types, type_tags = [], [], []

        # Concentration EPA+DHA (oméga) = (EPA+DHA mg/cap) / poids capsule mg.
        concentration = None
        if ptype == "omega3":
            epa_v = r.get("EPA (mg/dose)") or 0
            dha_v = r.get("DHA (mg/dose)") or 0
            cap_mg = _omega_cap_mg(prod)
            if (epa_v or dha_v) and cap_mg:
                concentration = round((epa_v + dha_v) / cap_mg, 3)

        it = {
            "produit": prod, "taille": size, "type": ptype, "url": url, "date": r["Date"],
            "prix": r.get("Prix (€)"),
            "pxkgProt": r.get("Prix/kg protéine (€)"),
            "cout30": r.get("Cout/30g protéine (€)") or r.get("Coût/30g protéine (€)"),
            "prot": r.get("Protéines (g/100g)"),
            "coutGOmega": r.get("Coût/g EPA+DHA (€)") or r.get("Cout/g EPA+DHA (€)"),
            "coutKgCrea": r.get("Coût/kg créatine (€)") or r.get("Cout/kg créatine (€)"),
            "epa": r.get("EPA (mg/dose)"), "dha": r.get("DHA (mg/dose)"),
            "categorie": str(r.get("Catégorie") or ""),
            "en_stock": r.get("En stock"), "limited": bool(r.get("Vente limitée")),
            "sweeteners": sweeteners, "wheyTypes": whey_types, "typeTags": type_tags,
            # Champs dérivés pour le recommandeur interactif
            "concentration": concentration,
            "ifos": "ifos" in type_tags,
            "tg": "form_tg" in type_tags,
            "creapure": "creapure" in type_tags,
            "monohydrate": "monohydrate" in type_tags,
            "wheyTier": _whey_tier(whey_types) if ptype == "whey" else None,
            "sansEdulcorant": "sans_edulcorant" in sweeteners,
            "isDeal": deal.get((prod, size), False),
        }
        it["badges"] = _reco_badges(it)
        if it["limited"]:
            it["badges"].insert(0, ["Vente limitée · 12 h", "amber"])
        items.append(it)
    return items


def _reco_deal_card(it) -> str:
    kind = it["type"] if it["type"] in RECO_KIND else "whey"
    k = RECO_KIND[kind]
    return (
        "<div class='deal-card'><div class='flame'>🔥 Prix en baisse</div>"
        f"<h3>{_esc(it['produit'])}</h3>"
        f"<div class='size'>Format {_esc(it['taille'])} · {_reco_fmt_eur(it.get('prix'))}</div>"
        f"<div class='deal-metric' style='color:{k['accent']}'>{_reco_fmt_eur(it.get(k['metric']), k['d'])} <small>{k['unit']}</small></div>"
        f"<a class='cta sm' style='background:{k['accent']}' href='{_esc(it['url'])}' "
        "target='_blank' rel='noopener'>Voir →</a></div>"
    )


RECO_CSS = """
:root{--whey:#2563eb;--omega:#e8920a;--crea:#7c5cdb;--deal:#ff6b35;--ink:#16203a;--muted:#667085;--bg:#f6f8fb;--card:#fff;}
*{box-sizing:border-box;margin:0;padding:0;}
body{font-family:'Inter',system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--ink);line-height:1.55;-webkit-font-smoothing:antialiased;}
a{color:inherit;text-decoration:none;}
.wrap{max-width:1080px;margin:0 auto;padding:0 22px;}
.hero{background:linear-gradient(135deg,#16306e 0%,#2563eb 55%,#0ea5e9 100%);color:#fff;padding:64px 0 76px;position:relative;overflow:hidden;}
.hero::after{content:'';position:absolute;inset:0;background:radial-gradient(circle at 82% -15%,rgba(255,255,255,.20),transparent 46%);pointer-events:none;}
.hero .wrap{position:relative;z-index:1;}
.eyebrow{display:inline-block;font-size:12px;font-weight:600;letter-spacing:1.2px;text-transform:uppercase;background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.25);padding:6px 13px;border-radius:30px;margin-bottom:18px;}
.hero h1{font-size:44px;font-weight:800;letter-spacing:-1.4px;margin-bottom:14px;}
.hero .lead{font-size:18px;opacity:.93;max-width:600px;}
.stats{display:flex;gap:14px;flex-wrap:wrap;margin-top:30px;}
.stat{background:rgba(255,255,255,.13);border:1px solid rgba(255,255,255,.22);border-radius:14px;padding:13px 20px;}
.stat b{font-size:26px;font-weight:800;display:block;line-height:1.1;}
.stat span{font-size:11px;opacity:.85;text-transform:uppercase;letter-spacing:.6px;}
section{padding:50px 0;}
.sec-head{margin-bottom:26px;}
.sec-head h2{font-size:27px;font-weight:800;letter-spacing:-.6px;}
.sec-head p{color:var(--muted);margin-top:5px;font-size:15px;}
.pick-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:20px;}
.pick-card{background:var(--card);border:1px solid #e7ebf0;border-radius:20px;padding:26px 24px;position:relative;overflow:hidden;transition:transform .16s ease,box-shadow .16s ease;}
.pick-card:hover{transform:translateY(-4px);box-shadow:0 16px 36px rgba(20,40,80,.12);}
.topbar{height:5px;position:absolute;top:0;left:0;right:0;}
.kind{display:inline-flex;align-items:center;gap:6px;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.6px;padding:5px 11px;border-radius:24px;margin-bottom:15px;}
.pick-card h3{font-size:18px;font-weight:700;margin-bottom:4px;line-height:1.3;}
.size{color:var(--muted);font-size:13px;margin-bottom:16px;}
.metric{font-size:34px;font-weight:800;letter-spacing:-1.2px;}
.metric small{font-size:13px;font-weight:500;color:var(--muted);letter-spacing:0;}
.price{font-size:13px;color:var(--muted);margin-top:6px;}
.chips{margin:16px 0 20px;display:flex;flex-wrap:wrap;gap:6px;min-height:8px;}
.chip{font-size:11px;padding:3px 9px;border-radius:20px;font-weight:500;}
.chip-green{background:#e7f6ee;color:#1d7150;}.chip-red{background:#fdeeee;color:#b23b3b;}
.chip-blue{background:#e8f1fd;color:#2257a8;}.chip-purple{background:#efeafb;color:#5a45b0;}
.chip-amber{background:#fdf3e0;color:#9a6206;}.chip-tier{background:#eef0f4;color:#374151;font-weight:700;}
/* Recommandeur interactif */
.reco{background:var(--card);border:1px solid #e7ebf0;border-radius:22px;overflow:hidden;}
.reco-cats{display:flex;gap:8px;padding:16px 16px 0;flex-wrap:wrap;}
.reco-cat{flex:1;min-width:150px;display:inline-flex;align-items:center;justify-content:center;gap:8px;padding:15px;border-radius:14px;border:1.5px solid #e7ebf0;background:#fff;cursor:pointer;font-weight:700;font-size:14px;color:var(--muted);transition:all .15s;}
.reco-cat:hover{border-color:#cdd6e2;}
.reco-cat.active{color:#fff;border-color:transparent;}
.reco-crit{padding:18px 22px;border-bottom:1px solid #f0f3f7;display:flex;flex-direction:column;gap:13px;}
.crit-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap;}
.crit-lbl{font-size:11px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.5px;min-width:135px;}
.seg{display:inline-flex;gap:3px;background:#f1f4f8;border-radius:11px;padding:3px;flex-wrap:wrap;}
.seg button{border:0;background:none;padding:7px 13px;border-radius:9px;font-size:13px;font-weight:600;color:var(--muted);cursor:pointer;transition:all .12s;}
.seg button.active{background:#fff;color:var(--ink);box-shadow:0 1px 3px rgba(0,0,0,.09);}
.toggle{border:1.5px solid #e7ebf0;background:#fff;padding:7px 13px;border-radius:11px;font-size:13px;font-weight:600;color:var(--muted);cursor:pointer;display:inline-flex;align-items:center;gap:7px;}
.toggle.on{border-color:#2563eb;background:#e8f1fd;color:#1d4795;}
.toggle .dot{width:8px;height:8px;border-radius:50%;background:#cbd3de;}
.toggle.on .dot{background:#2563eb;}
.reco-out{padding:24px 22px;}
.reco-why{font-size:13px;color:var(--muted);margin-bottom:18px;}
.reco-why b{color:var(--ink);font-weight:700;}
.reco-best{border:1px solid #e7ebf0;border-radius:18px;padding:26px 24px;position:relative;overflow:hidden;background:#fff;}
.reco-best .crown{position:absolute;top:18px;right:22px;font-size:13px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;opacity:.85;}
.reco-best-name{font-size:21px;font-weight:800;letter-spacing:-.5px;margin-bottom:3px;line-height:1.25;}
.reco-alts{margin-top:22px;}
.reco-alts h4{font-size:12px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.6px;margin-bottom:11px;}
.reco-empty{text-align:center;padding:34px 20px;color:var(--muted);font-size:14px;}
.cta{display:inline-flex;align-items:center;gap:6px;font-weight:600;font-size:14px;padding:11px 17px;border-radius:13px;color:#fff;transition:filter .15s;}
.cta:hover{filter:brightness(1.07);}
.cta.sm{font-size:13px;padding:8px 14px;border-radius:11px;margin-top:12px;}
.rank-list{background:var(--card);border:1px solid #e7ebf0;border-radius:20px;overflow:hidden;}
.rank-row{display:flex;align-items:center;gap:16px;padding:16px 22px;border-top:1px solid #f0f3f7;}
.rank-row:first-child{border-top:0;}
.rank-row .n{font-size:17px;font-weight:800;color:var(--muted);width:26px;text-align:center;flex:none;}
.rank-row .name{flex:1;font-weight:600;min-width:0;}
.rank-row .name a{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.rank-row .name span{display:block;font-weight:400;font-size:12px;color:var(--muted);}
.rank-row .val{font-weight:800;color:var(--whey);white-space:nowrap;}
.rank-row .val small{font-weight:500;color:var(--muted);font-size:11px;}
.deal-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:16px;}
.deal-card{background:linear-gradient(135deg,#fff,#fff7f3);border:1px solid #ffd9c7;border-radius:17px;padding:20px;}
.deal-card .flame{font-size:12px;font-weight:700;color:var(--deal);letter-spacing:.3px;}
.deal-card h3{font-size:15px;font-weight:700;margin:7px 0 2px;line-height:1.3;}
.deal-card .deal-metric{margin-top:9px;font-weight:800;font-size:17px;}
.deal-card .deal-metric small{font-weight:500;font-size:11px;color:var(--muted);}
.edu-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:18px;}
.edu-card{background:var(--card);border:1px solid #e7ebf0;border-radius:17px;padding:24px;}
.edu-card .ico{font-size:26px;margin-bottom:11px;}
.edu-card h4{font-size:16px;font-weight:700;margin-bottom:7px;}
.edu-card p{color:var(--muted);font-size:14px;}
.big-cta{text-align:center;margin-top:8px;}
.big-cta a{display:inline-flex;align-items:center;gap:9px;background:var(--ink);color:#fff;padding:15px 28px;border-radius:14px;font-weight:600;font-size:15px;transition:transform .15s;}
.big-cta a:hover{transform:translateY(-2px);}
footer{padding:42px 0 64px;color:var(--muted);font-size:13px;text-align:center;border-top:1px solid #e7ebf0;margin-top:20px;}
footer a{color:var(--whey);font-weight:600;}
footer .disclaimer{max-width:560px;margin:10px auto 0;font-size:12px;opacity:.85;}
@media(max-width:600px){.hero h1{font-size:32px;}.hero{padding:48px 0 56px;}section{padding:38px 0;}}
"""


def generate_recommendations(rows=None, cfg: "SiteConfig" = HSN_CFG):
    """Génère docs/<cfg.reco_docs> — page vitrine grand public."""
    if rows is None:
        rows = load_rows(cfg)

    items = _recommendation_data(rows)
    dates = sorted({str(r.get("Date", "")) for r in rows if r.get("Date")})
    n_days = len(dates)
    today_str = date.fromisoformat(dates[-1]).strftime("%d/%m/%Y") if dates else "—"

    def in_stock(it):
        return (it.get("en_stock") is True or it["limited"]) and it.get("date") == dates[-1]

    # Données embarquées pour le recommandeur JS : items en stock, métrique de
    # classement présente. Les whey sont restreintes à la catégorie "Whey" (≥70 %)
    # pour ne pas mélanger les aliments enrichis dans les recommandations protéine.
    embed = []
    for it in items:
        t = it["type"]
        if t not in RECO_KIND or not in_stock(it):
            continue
        metric = it.get(RECO_KIND[t]["metric"])
        if metric is None:
            continue
        if t == "whey" and it.get("categorie") != "Whey":
            continue
        embed.append({
            "p": it["produit"], "s": it["taille"], "t": t, "u": it["url"],
            "px": it.get("prix"), "m": metric,
            "tier": it.get("wheyTier"), "se": it.get("sansEdulcorant"),
            "conc": it.get("concentration"), "ifos": it.get("ifos"), "tg": it.get("tg"),
            "creapure": it.get("creapure"), "mono": it.get("monohydrate"),
            "deal": it.get("isDeal"), "b": it.get("badges"),
        })
    data_json = json.dumps(embed, ensure_ascii=False)

    deals = [it for it in items if it.get("isDeal") and in_stock(it)]
    deals = sorted(deals, key=lambda it: (it["type"], it.get(RECO_KIND.get(it["type"], RECO_KIND["whey"])["metric"]) or 9e9))[:6]

    n_products = len({it["produit"] for it in items if in_stock(it)})
    n_deals = len(deals)

    # JS du recommandeur (données + logique de filtrage/tri). Concaténation simple
    # (pas de f-string) car le code JS contient des accolades littérales.
    drawings = {"whey": theme.draw("soja-whey"), "omega3": theme.draw("omega-3"),
                "creatine": theme.draw("creatine")}
    reco_js = "const DRAW = " + json.dumps(drawings) + ";\nconst ITEMS = " + data_json + ";\n" + r"""
const KIND = {
  whey:{label:'Whey & protéines',accent:'#2563eb',soft:'#e8f1fd',icon:'💪',unit:'/ kg de protéine',d:2},
  omega3:{label:'Oméga-3',accent:'#e8920a',soft:'#fdf3e0',icon:'🐟',unit:"/ g d'EPA+DHA",d:3},
  creatine:{label:'Créatine',accent:'#7c5cdb',soft:'#efeafb',icon:'⚡',unit:'/ kg',d:2}
};
let cat = 'whey';
const crit = {whey:{tier:'all',se:false}, omega3:{minConc:50,ifos:true,tg:false}, creatine:{type:'all'}};
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function eur(v,d){return (v==null)?'—':(Number(v).toFixed(d).replace('.',',')+' €');}
function chips(b){return (b||[]).map(x=>`<span class='chip chip-${x[1]}'>${esc(x[0])}</span>`).join('');}
function setCat(c){cat=c;renderCats();renderCrit();renderOut();}
function setC(k,v){crit[cat][k]=v;renderCrit();renderOut();}
function togC(k){crit[cat][k]=!crit[cat][k];renderCrit();renderOut();}
function renderCats(){
  document.getElementById('recoCats').innerHTML=Object.keys(KIND).map(c=>{
    const k=KIND[c], a=c===cat;
    return `<button class='reco-cat ${a?'active':''}' aria-pressed="${a}" onclick='setCat("${c}")'>${DRAW[c]} ${c==='whey'?'Protéines':k.label}</button>`;
  }).join('');
}
function seg(key,opts){
  return `<div class='seg'>`+opts.map(o=>`<button class='${crit[cat][key]===o[0]?'active':''}' onclick='setC("${key}",${JSON.stringify(o[0])})'>${esc(o[1])}</button>`).join('')+`</div>`;
}
function toggle(key,label){
  return `<button class='toggle ${crit[cat][key]?'on':''}' onclick='togC("${key}")'><span class='dot'></span>${esc(label)}</button>`;
}
function renderCrit(){
  const el=document.getElementById('recoCrit'); let h='';
  if(cat==='whey'){
    h+=`<div class='crit-row'><span class='crit-lbl'>Gamme</span>`+seg('tier',[['all','Toutes'],['vegan','Végétale'],['basique','Basique'],['superieure','Supérieure']])+`</div>`;
    h+=`<div class='crit-row'><span class='crit-lbl'>Préférence</span>`+toggle('se','Sans édulcorant')+`</div>`;
  } else if(cat==='omega3'){
    h+=`<div class='crit-row'><span class='crit-lbl'>Concentration EPA+DHA</span>`+seg('minConc',[[30,'≥ 30%'],[50,'≥ 50%'],[60,'≥ 60%']])+`</div>`;
    h+=`<div class='crit-row'><span class='crit-lbl'>Qualité / pureté</span>`+toggle('ifos','Mention IFOS')+toggle('tg','Forme TG')+`</div>`;
  } else {
    h+=`<div class='crit-row'><span class='crit-lbl'>Type</span>`+seg('type',[['all','Tous'],['creapure','Creapure®'],['mono','Monohydrate']])+`</div>`;
  }
  el.innerHTML=h;
}
function matchItem(it){
  if(it.t!==cat) return false;
  if(cat==='whey'){const c=crit.whey; if(c.tier!=='all'&&it.tier!==c.tier)return false; if(c.se&&!it.se)return false;}
  else if(cat==='omega3'){const c=crit.omega3; if(c.ifos&&!it.ifos)return false; if(c.tg&&!it.tg)return false; if(it.conc==null||it.conc*100<c.minConc)return false;}
  else {const c=crit.creatine; if(c.type==='creapure'&&!it.creapure)return false; if(c.type==='mono'&&!it.mono)return false;}
  return true;
}
function critSummary(){
  if(cat==='whey'){const c=crit.whey,p=[]; p.push(c.tier==='all'?'toutes gammes':'gamme '+({vegan:'végétale',basique:'basique',superieure:'supérieure'}[c.tier])); if(c.se)p.push('sans édulcorant'); return p.join(', ');}
  if(cat==='omega3'){const c=crit.omega3,p=['concentration ≥ '+c.minConc+'%']; if(c.ifos)p.push('IFOS'); if(c.tg)p.push('forme TG'); return p.join(', ');}
  const c=crit.creatine; return c.type==='all'?'tous types':(c.type==='creapure'?'Creapure®':'monohydrate');
}
function renderOut(){
  const k=KIND[cat];
  const list=ITEMS.filter(matchItem).sort((a,b)=>a.m-b.m);
  const why=`<div class='reco-why'><b>${list.length}</b> produit${list.length>1?'s':''} correspond${list.length>1?'ent':''} à : ${esc(critSummary())}.</div>`;
  if(!list.length){
    document.getElementById('recoOut').innerHTML=why+`<div class='reco-empty'>Aucun produit ne coche tous ces critères en stock. Essaie d'en assouplir un.</div>`;
    return;
  }
  const best=list[0];
  const bestHtml=`<div class='reco-best'><div class='topbar' style='background:${k.accent}'></div>`
    +`<div class='kind' style='background:${k.soft};color:${k.accent}'>${k.icon} ${k.label}</div>`
    +`<div class='crown' style='color:${k.accent}'>★ Notre reco</div>`
    +`<div class='reco-best-name'>${esc(best.p)}</div>`
    +`<div class='size'>Format ${esc(best.s)}</div>`
    +`<div class='metric'>${eur(best.m,k.d)}<small> ${k.unit}</small></div>`
    +`<div class='price'>soit ${eur(best.px,2)} le format</div>`
    +`<div class='chips'>${chips(best.b)}</div>`
    +`<a class='cta' style='background:${k.accent}' href='${esc(best.u)}' target='_blank' rel='noopener'>Voir le produit →</a></div>`;
  const alts=list.slice(1,4);
  let altHtml='';
  if(alts.length){
    altHtml=`<div class='reco-alts'><h4>Autres choix qui correspondent</h4><div class='rank-list'>`
      +alts.map((it,i)=>`<div class='rank-row'><div class='n'>${i+2}</div>`
        +`<div class='name'><a href='${esc(it.u)}' target='_blank' rel='noopener'>${esc(it.p)}</a>`
        +`<span>Format ${esc(it.s)} · ${eur(it.px,2)}</span></div>`
        +`<div class='val' style='color:${k.accent}'>${eur(it.m,k.d)}<small> ${k.unit}</small></div></div>`).join('')
      +`</div></div>`;
  }
  document.getElementById('recoOut').innerHTML=why+bestHtml+altHtml;
}
renderCats();renderCrit();renderOut();
"""

    deals_section = ""
    if deals:
        deals_section = (
            "<section><div class='wrap'>"
            "<div class='sec-head'><h2>🔥 Les bons plans du moment</h2>"
            "<p>Produits dont le prix est passé sous leur moyenne des derniers jours.</p></div>"
            f"<div class='deal-grid'>{''.join(_reco_deal_card(it) for it in deals)}</div>"
            "</div></section>"
        )

    edu = [
        ("🏷️", "Le prix affiché peut tromper",
         "Un pot moins cher n'est pas forcément le meilleur achat : tout dépend de la quantité de protéines réellement dedans. Le bon repère, c'est le <b>coût pour 1 kg de protéine pure</b> — c'est ce qui classe les produits ici."),
        ("🥛", "Isolat ou concentré ?",
         "Le <b>concentré</b> (70-80 % de protéines) offre le meilleur rapport qualité-prix pour la plupart des gens. L'<b>isolat</b> (≥ 90 %) est plus pur, pauvre en lactose et glucides — utile si tu digères mal le lactose ou surveilles tes macros."),
        ("🍃", "Édulcorants : une question de goût",
         "Sucralose et acésulfame-K sont considérés sûrs aux doses utilisées, mais certains préfèrent les éviter. Des versions <b>sans édulcorant</b> ou à la <b>stévia</b> existent — repère-les via les badges sur chaque produit."),
        ("⚡", "Le prix du monohydrate",
         "Creapure® est une marque de matière première. Vérifie aussi les analyses du produit fini. <a href='guide-creatine.html'>Lire le guide créatine →</a>"),
        ("🐟", "La composition des capsules",
         "Le filtre IFOS repère la mention sur la fiche. Vérifie le rapport du lot et compare les prix par gramme d’EPA et de DHA. <a href='guide-omega-3.html'>Utiliser le calculateur →</a>"),
        ("📅", "Mis à jour chaque jour",
         f"Les prix sont relevés automatiquement sur {cfg.site_domain} chaque jour. Le badge « prix en baisse » signale les produits passés sous leur moyenne récente — pratique pour saisir une promo."),
    ]
    edu_html = "".join(
        f"<div class='edu-card'><div class='ico'>{ico}</div><h4>{title}</h4><p>{body}</p></div>"
        for ico, title, body in edu
    )

    # Lien croisé vers le dashboard de l'autre site (nav inter-sites). Le token
    # __OTHER_DASHBOARD_HREF__ est résolu à l'écriture (versions racine vs docs).
    other_cta = other_foot = ""
    if cfg.other_brand:
        other_cta = (
            f"<a href='__OTHER_DASHBOARD_HREF__' style='margin-left:14px'>"
            f"📊 Suivi {cfg.other_brand} →</a>"
        )
        other_foot = f" &nbsp;·&nbsp; <a href='__OTHER_DASHBOARD_HREF__'>Suivi {cfg.other_brand}</a>"

    html = (
        "<!DOCTYPE html>\n<html lang='fr'>\n<head>\n<meta charset='UTF-8'>\n"
        "<meta name='viewport' content='width=device-width, initial-scale=1.0'>\n"
        f"<title>Guide nutrition sportive {cfg.brand} — meilleurs rapports qualité-prix ({today_str})</title>\n"
        + _share_meta(
            f"Guide nutrition sportive {cfg.brand} — meilleurs rapports qualité-prix",
            f"Les meilleures whey, oméga-3 et créatine de {cfg.brand} au meilleur rapport "
            "qualité-prix, mis à jour chaque jour.",
            cfg.reco_docs) +
        f"<style>{RECO_CSS}{theme.CSS}</style>\n</head>\n<body>\n"
        f"{theme.NAV}"
        # Hero
        "<header class='hero'><div class='wrap'>"
        f"<span class='eyebrow'>Guide indépendant · {cfg.site_domain}</span>"
        f"{theme.ART}<h1>Ta sélection <em>{cfg.brand}</em></h1>"
        "<p class='lead'>Choisis tes critères pour classer les formats disponibles selon leur coût réel.</p>"
        "<div class='stats'>"
        f"<div class='stat'><b>{n_products}</b><span>produits suivis</span></div>"
        f"<div class='stat'><b>{n_days}</b><span>jours d'historique</span></div>"
        f"<div class='stat'><b>{n_deals}</b><span>bons plans actifs</span></div>"
        "</div></div></header>\n"
        # Recommandeur interactif
        "<section><div class='wrap'>"
        "<div class='sec-head'><h2>Quel produit te convient ?</h2></div>"
        "<div class='reco'>"
        "<div class='reco-cats' id='recoCats'></div>"
        "<div class='reco-crit' id='recoCrit'></div>"
        "<div class='reco-out' id='recoOut'></div>"
        "</div></div></section>\n"
        # Deals
        f"{deals_section}\n"
        # Education
        "<section><div class='wrap'>"
        "<div class='sec-head'><h2>Comment bien choisir ?</h2>"
        "<p>L'essentiel pour ne pas se faire avoir, en 30 secondes.</p></div>"
        f"<div class='edu-grid'>{edu_html}</div>"
        "</div></section>\n"
        # CTA dashboard
        "<section style='padding-top:0'><div class='wrap big-cta'>"
        "<a href='__COMPARATIF_HREF__'>⚔️ Comparer avec les autres sites →</a>"
        f"<a href='__DASHBOARD_HREF__'>📊 Explorer les données {cfg.brand} &amp; graphiques →</a>"
        f"{other_cta}"
        "</div></section>\n"
        # Footer
        "<footer><div class='wrap'>"
        f"Dernière mise à jour : {today_str}"
        " &nbsp;·&nbsp; <a href='__COMPARATIF_HREF__'>Comparatif tous sites</a>"
        f" &nbsp;·&nbsp; <a href='__DASHBOARD_HREF__'>Dashboard {cfg.brand}</a>"
        f"{other_foot}"
        " &nbsp;·&nbsp; <a href='https://github.com/Aurel456/whey_price_tracker' target='_blank' rel='noopener'>Code source</a>"
        f"<p class='disclaimer'>Projet personnel, non affilié à {cfg.brand}. Prix relevés automatiquement "
        f"sur le site de {cfg.brand} et donnés à titre indicatif — vérifie toujours le prix sur le site avant d'acheter.</p>"
        "</div></footer>\n"
        f"<script>\n{reco_js}\n</script>\n"
        "</body>\n</html>\n"
    )

    docs_dir = DOCS_DIR
    docs_dir.mkdir(exist_ok=True)
    pages_html = (html.replace("__DASHBOARD_HREF__", cfg.dashboard_docs)
                      .replace("__COMPARATIF_HREF__", COMPARATIF_DOCS)
                      .replace("__OTHER_DASHBOARD_HREF__", cfg.other_dashboard_docs))
    out = docs_dir / cfg.reco_docs
    out.write_text(pages_html, encoding="utf-8")
    print(f"Recommandations : {out}")


# ── Comparatif multi-sites (accueil GitHub Pages) ─────────────────────────────
# La page reco est mono-site par construction (un SiteConfig = un historique). Le
# comparatif est la couche au-dessus : il relit le dernier snapshot de CHAQUE
# site et les met face à face. C'est lui l'accueil public (docs/index.html) ;
# les pages reco par site sont un cran plus loin (docs/hsn.html, myprotein.html).
COMPARATIF_DOCS = "index.html"

# En dessous de cet écart (%), deux sites sont considérés à égalité sur une
# catégorie : l'écart est dans le bruit (arrondis, promo d'un jour) et n'a aucune
# valeur de conseil.
TIE_PCT = 3

# Présentation courte de chaque marchand, par `SiteConfig.name`. Factuel et
# vérifiable uniquement (pays, positionnement, ce qui est publié sur les fiches) —
# la page se veut un comparatif indépendant, pas une page de promotion.
SITE_BLURBS = {
    "Nutrimuscle": "Whey Native et Isolate par parfum, avec la teneur pour 100 g de poudre. Créatine micronisée nature.",
    "ESN": "Ultrapure Creatine nature. Les variantes aromatisées sont exclues.",
    "Bulk": "Créatine monohydrate nature en poudre. Prix affichés sur la fiche française hors codes de réduction.",
    "Nutripure": "Trois fiches suivies dans leur format par défaut. La teneur en protéines est celle de la poudre vendue (N × 6,25).",
    "HSN": "Marchand espagnol qui fabrique ses propres gammes (Sport Series, Raw Series, "
           "Essential Series). Fiches produit détaillées : profil d'acides aminés complet, "
           "origine des matières premières, certifications (IFOS sur les oméga-3).",
    "MyProtein": "Marque britannique du groupe THG, l'une des plus connues d'Europe. Catalogue "
                 "très large et prix affichés souvent barrés par des promotions permanentes, "
                 "ce qui rend le coût réel difficile à évaluer sans le recalculer.",
}

# S'ajoute à RECO_CSS (variables, hero, chips, edu-grid, footer déjà définis là).
COMPARATIF_CSS = """
.vs-block{background:var(--card);border:1px solid #e7ebf0;border-radius:20px;padding:24px;margin-bottom:20px;}
.vs-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:18px;}
.vs-head .kind{margin-bottom:0;}
.vs-crit{color:var(--muted);font-size:13px;}
.vs-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:16px;}
.vs-card{border:1px solid #e7ebf0;border-radius:16px;padding:20px;background:#fbfcfe;display:flex;flex-direction:column;}
.vs-card-win{border-color:#b9d4ff;background:#f4f8ff;box-shadow:0 6px 20px rgba(37,99,235,.08);}
.vs-site{display:flex;align-items:center;justify-content:space-between;gap:8px;font-weight:800;font-size:15px;margin-bottom:10px;}
.vs-win{font-size:10px;font-weight:800;background:#e7f6ee;color:#1d7150;padding:3px 9px;border-radius:20px;letter-spacing:.3px;}
.vs-lose{font-size:10px;font-weight:800;background:#f4f5f7;color:#8a94a6;padding:3px 9px;border-radius:20px;}
.vs-tie{font-size:10px;font-weight:800;background:#eef2f8;color:#4a5568;padding:3px 9px;border-radius:20px;}
.site-blurb{color:var(--muted);font-size:13.5px;margin-top:12px;line-height:1.5;}
.vs-metric{font-size:28px;font-weight:800;letter-spacing:-1px;line-height:1.15;}
.vs-metric small{font-size:12px;font-weight:500;color:var(--muted);letter-spacing:0;}
.vs-card h4{font-size:15px;font-weight:700;margin:12px 0 3px;line-height:1.35;}
.vs-card h4 a:hover{color:var(--whey);}
.vs-sub{color:var(--muted);font-size:13px;}
.vs-link{margin-top:auto;padding-top:12px;font-size:13px;font-weight:600;color:var(--whey);}
.vs-ecart{margin-top:16px;padding-top:14px;border-top:1px dashed #e2e8f0;color:var(--muted);font-size:13px;}
.site-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:18px;}
.site-card{background:var(--card);border:1px solid #e7ebf0;border-radius:18px;padding:24px;}
.site-card h3{font-size:19px;font-weight:800;margin-bottom:3px;}
.site-links{display:flex;gap:9px;flex-wrap:wrap;margin-top:16px;}
.site-links .cta{background:var(--ink);color:#fff;padding:10px 16px;border-radius:11px;font-weight:600;font-size:13px;display:inline-block;}
.site-links .cta.ghost{background:#fff;color:var(--ink);border:1px solid #d8dee8;}
.method{background:#fff;border:1px solid #e7ebf0;border-left:4px solid var(--whey);border-radius:14px;padding:22px 24px;}
.method h3{font-size:16px;font-weight:800;margin-bottom:7px;}
.method p{color:var(--muted);font-size:14px;}
.method a{color:var(--whey);font-weight:600;}
@media(max-width:600px){.vs-block{padding:18px 16px;}}
"""


def _site_snapshot(cfg: "SiteConfig") -> dict:
    """Dernier état d'un site : items en stock + méta (nb produits, jours suivis)."""
    rows = load_rows(cfg)
    items = [it for it in _recommendation_data(rows) if it.get("en_stock") is True or it["limited"]]
    dates = sorted({str(r.get("Date", "")) for r in rows if r.get("Date")})
    recent = defaultdict(list)
    lows = defaultdict(dict)
    metrics = {"whey": "Prix/kg protéine (€)", "creatine": "Coût/kg créatine (€)",
               "omega3": "Coût/g EPA+DHA (€)"}
    if dates:
        last = date.today()
        for row in rows:
            if not row["Date"] or (row["En stock"] is not True and not row.get("Vente limitée")) or (row["Prix (€)"] or 0) <= 0:
                continue
            age = (last - date.fromisoformat(row["Date"])).days
            key = row["URL"], row["Taille"], row["Produit"]
            if age < 30:
                recent[key].append([row["Date"], row["Prix (€)"]])
            # Comparer la métrique calculée à la date du relevé, même si la recette a changé.
            cost = row.get(metrics.get(row["Type produit"]))
            if not cost or cost <= 0 or age >= 180:
                continue
            for window in (90, 180):
                if age >= window:
                    continue
                prev = lows[key].get(window)
                days = prev["days"] + 1 if prev else 1
                if not prev or cost < prev["cost"] or (cost == prev["cost"] and row["Date"] >= prev["date"]):
                    lows[key][window] = dict(cost=cost, date=row["Date"], price=row["Prix (€)"], days=days)
                else:
                    prev["days"] = days
    return {
        "recent": recent, "lows": lows,
        "cfg": cfg,
        "items": items,
        "n_produits": len({it["produit"] for it in items}),
        "n_releves": len(rows),
        "dates": dates,
    }


def _best_of(items, kind: str):
    """Meilleure offre d'une catégorie selon la métrique de coût réel du type."""
    metric = RECO_KIND[kind]["metric"]
    pool = [
        it for it in items
        if it["type"] == kind and (it.get(metric) or 0) > 0
        and (kind != "whey" or it.get("categorie") == "Whey")
    ]
    return min(pool, key=lambda it: it[metric]) if pool else None


def generate_comparatif(sites: list) -> None:
    """Compare les offres en stock par famille et par marchand."""
    snaps = [_site_snapshot(cfg) for cfg in sites]
    snaps = [s for s in snaps if s["dates"]]
    if not snaps:
        print("Comparatif : aucun site avec des données, page non générée.")
        return

    all_dates = sorted({d for s in snaps for d in s["dates"]})
    today_str = date.fromisoformat(all_dates[-1]).strftime("%d/%m/%Y")
    today = date.today()
    for snap in snaps:
        # Uniquement le dernier relevé du marchand. Ne jamais réintroduire
        # une variante disparue ou épuisée lors d'un relevé plus récent.
        last = snap["dates"][-1]
        snap["expired"] = not 0 <= (today - date.fromisoformat(last)).days <= 7
        snap["items"] = [it for it in snap["items"]
                         if not snap["expired"] and it["date"] == last
                         and (it["en_stock"] is True or it["limited"])]
        # Une whey peut être à la fois native et microfiltrée.
        for it in snap["items"]:
            it["ranges"] = [it["wheyTier"]] if it["wheyTier"] else []
            if it["wheyTier"] == "superieure":
                it["ranges"] = [key for key, tag in (("native", "native"), ("cfm", "isolat_cfm"))
                                if tag in it["wheyTypes"]]
        snap["n_produits"] = len({it["produit"] for it in snap["items"]})
    tot_produits = sum(s["n_produits"] for s in snaps)
    tot_releves  = sum(s["n_releves"] for s in snaps)

    matches = []
    tiers = {"native": "Whey native", "cfm": "Isolat CFM", "basique": "Gamme classique",
             "vegan": "Protéines végétales", "autre": "Autres protéines"}
    families = [("whey", t) for t in tiers] + [("creatine", ""), ("omega3", "")]
    for kind, tier in families:
        k = RECO_KIND[kind]
        entries = []
        for snap in snaps:
            pool = [it for it in snap["items"] if not tier or tier in it["ranges"]]
            best = _best_of(pool, kind)
            if best:
                entries.append({"site": snap["cfg"], "it": best, "m": best[k["metric"]]})
        if not entries:
            continue
        entries.sort(key=lambda e: e["m"])
        ecart = None
        if len(entries) > 1 and entries[0]["m"]:
            ecart = round((entries[-1]["m"] - entries[0]["m"]) / entries[0]["m"] * 100)
        # Seuil appliqué avant arrondi, y compris si un troisième site est plus cher.
        low = entries[0]["m"]
        for entry in entries:
            entry["near"] = entry["m"] < low * (1 + TIE_PCT / 100)
        tie = len(entries) > 1 and entries[1]["near"]
        matches.append({"kind": kind, "meta": k, "entries": entries, "tier": tier,
                        "ecart": ecart, "tie": tie})

    def build() -> str:
        def reco_href(cfg):
            return cfg.reco_docs

        def dash_href(cfg):
            return cfg.dashboard_docs

        # ── Match par catégorie
        match_html = ""
        for m in matches:
            k, kind = m["meta"], m["kind"]
            cards = ""
            for rank, e in enumerate(m["entries"]):
                it, cfg_e = e["it"], e["site"]
                multi = len(m["entries"]) > 1
                win = rank == 0 and multi and not m["tie"]
                if m["tie"] and e["near"]:
                    badge = "<span class='vs-tie'>≈ Prix équivalent</span>" if multi else ""
                elif win:
                    badge = "<span class='vs-win'>Le moins cher</span>"
                elif multi and m["entries"][0]["m"]:
                    badge = "<span class='vs-lose'>+{}%</span>".format(
                        round((e["m"] - m["entries"][0]["m"]) / m["entries"][0]["m"] * 100))
                else:
                    badge = ""
                chips_html = "".join(
                    "<span class='chip chip-{}'>{}</span>".format(_esc(b[1]), _esc(b[0]))
                    for b in it.get("badges", [])
                )
                cards += (
                    f"<div class='vs-card{' vs-card-win' if win else ''}'>"
                    f"<div class='vs-site'>{_esc(cfg_e.brand)}{badge}</div>"
                    f"<div class='vs-metric'>"
                    f"{_reco_fmt_eur(e['m'], k['d'])}<small> {k['unit']}</small></div>"
                    f"<h4><a href='{_esc(it['url'])}' target='_blank' rel='noopener'>{_esc(it['produit'])}</a></h4>"
                    f"<div class='vs-sub'>{_esc(it['taille'])} · {_reco_fmt_eur(it.get('prix'))} le format</div>"
                    f"<div class='vs-sub'>Relevé du {date.fromisoformat(it['date']).strftime('%d/%m/%Y')}</div>"
                    f"<div class='chips'>{chips_html}</div>"
                    f"<a class='vs-link' href='{reco_href(cfg_e)}'>Voir tout {_esc(cfg_e.brand)} →</a>"
                    "</div>"
                )
            tier = m["tier"]
            label = tiers.get(tier, k["label"])
            note = ""
            if m["tie"]:
                note = f"Les deux premières offres sont à moins de {TIE_PCT} % d’écart."
            elif len(m["entries"]) == 1:
                note = "Un seul marchand propose une offre comparable."
            match_html += (
                f"<div class='vs-block' data-kind='{kind}' data-tier='{tier}' data-label='{_esc(label)}'>"
                f"<div class='vs-head'><span class='vs-crit'><b>{_esc(label)}</b> · Classement par {k['unit_long']}</span></div>"
                f"<div class='vs-grid'>{cards}</div>"
                + (f"<div class='vs-ecart'>{note}</div>" if note else "") + "</div>"
            )

        compared = [m for m in matches if len(m["entries"]) > 1]
        wins = defaultdict(int)
        for match in compared:
            if not match["tie"]:
                wins[match["entries"][0]["site"].brand] += 1
        max_ecart = max((m["ecart"] or 0 for m in compared), default=0)
        n_deals = sum(1 for s in snaps for it in s["items"] if it.get("isDeal"))
        findings = [
            ("01", "En tête par famille", " · ".join(f"{brand} ({n})" for brand, n in wins.items())
             if wins else "Aucun gagnant unique sur les familles comparées."),
            ("02", f"{max_ecart} % d’écart maximal",
             "Surcoût du marchand le plus cher par rapport au moins cher, parmi les meilleures offres de chaque gamme."),
            ("03", f"{n_deals} formats en baisse",
             "Leur coût au kilo de protéine est inférieur de plus de 5 % à leur moyenne historique."),
        ]
        findings_html = "".join(
            f"<div class='edu-card'><div class='ico'>{i}</div><h4>{_esc(t)}</h4><p>{_esc(d)}</p></div>"
            for i, t, d in findings
        )

        # ── Explorer par site
        site_cards = "".join(
            f"<div class='site-card'><h3>{_esc(s['cfg'].brand)}</h3>"
            f"<div class='vs-sub'>{_esc(s['cfg'].site_domain)} · {s['n_produits']} au classement · relevé du {date.fromisoformat(s['dates'][-1]).strftime('%d/%m/%Y')}</div>"
            f"<p class='site-blurb'>{_esc(SITE_BLURBS.get(s['cfg'].name, ''))}</p>"
            f"<div class='site-links'><a class='cta sm' href='{reco_href(s['cfg'])}'>Recommandations</a>"
            f"<a class='cta sm ghost' href='{dash_href(s['cfg'])}'>Historique des prix</a></div></div>"
            for s in snaps
        )

        brands = ", ".join(s["cfg"].brand for s in snaps)
        return (
            "<!DOCTYPE html>\n<html lang='fr'>\n<head>\n<meta charset='UTF-8'>\n"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>\n"
            "<title>Comparatif protéines, créatine &amp; oméga-3 — le vrai prix, mis à jour chaque jour</title>\n"
            + _share_meta(
                "Comparatif protéines, créatine & oméga-3 — le vrai prix, mis à jour chaque jour",
                "Comparatif indépendant et quotidien du coût réel de la whey, de la créatine et des "
                "oméga-3 sur les principaux sites de nutrition sportive.",
                COMPARATIF_DOCS) +
            f"<style>{RECO_CSS}{COMPARATIF_CSS}{theme.CSS}</style></head><body>{theme.NAV}"
            f"{theme.hero(today_str, len(snaps), tot_produits, len(all_dates), tot_releves)}"
            f"{theme.compare(snaps, RECO_KIND, match_html, today_str)}"
            f"{guides.teaser()}"
            "<section style='background:white'><div class='wrap'><div class='sec-head'><h2>Les prix en chiffres</h2></div>"
            f"<div class='edu-grid'>{findings_html}</div></div></section>"
            "<section id='sites'><div class='wrap'><div class='sec-head'><h2>Explorer par marchand</h2></div>"
            f"<div class='site-grid'>{site_cards}</div></div></section>\n"
            "<section style='padding-top:0'><div class='wrap'>"
            "<div class='method'><h3>Méthodologie, en bref</h3>"
            "<p>Les prix sont relevés automatiquement chaque jour sur les pages produit publiques, format par "
            "format. Les whey sont classées au <b>€/kg de protéine</b> (prix ÷ protéines réellement contenues, "
            "catégorie ≥ 70 % de protéines uniquement) ; les créatines au <b>€/kg de poudre</b> ; les oméga-3 au "
            "<b>€/g d'EPA+DHA</b> réellement présent, et non au poids d'huile. Les produits en rupture ou retirés "
            "du catalogue sont exclus des recommandations. "
            "<a href='https://github.com/Aurel456/whey_price_tracker' target='_blank' rel='noopener'>Le code est ouvert</a> "
            "— tout est vérifiable et critiquable.</p></div>"
            "</div></section>\n"
            "<section class='vp-data' id='data'><div class='wrap'><h2>Accéder aux données</h2>"
            "<p>Consulte les offres et les classements en JSON ou télécharge tout l’historique pour tes analyses.</p>"
            "<a href='api/v1/prices.json'>Offres · JSON</a>"
            "<a download href='api/v1/history.sqlite'>Historique · SQLite ↓</a></div></section>"
            "<footer><div class='wrap'>"
            f"Dernière mise à jour : {today_str}"
            " &nbsp;·&nbsp; <a href='https://github.com/Aurel456/whey_price_tracker' target='_blank' rel='noopener'>Code source</a>"
            f"<p class='disclaimer'>Projet personnel, sans affiliation ni lien commercial avec {_esc(brands)}. "
            "Les prix sont relevés automatiquement et donnés à titre indicatif — vérifie toujours le prix sur le "
            "site du marchand avant d'acheter.</p></div></footer>\n"
            "</body>\n</html>\n"
        )

    docs_dir = DOCS_DIR
    docs_dir.mkdir(exist_ok=True)
    out = docs_dir / COMPARATIF_DOCS
    out.write_text(build(), encoding="utf-8")
    print(f"Comparatif : {out}")


# ── API JSON (extension navigateur) ──────────────────────────────────────────
# Un seul fichier statique servi par GitHub Pages : l'extension le lit quand on
# visite une fiche produit et affiche le coût réel + l'historique du prix. Pas de
# backend, pas de scraping côté navigateur. Le contrat est versionné (v1/) : ne
# renommer aucun champ sans créer un v2/, les extensions installées ne se mettent
# pas à jour en même temps que le site.
API_DOCS = "api/v1/prices.json"
API_PRICE_DAYS = 120   # profondeur de l'historique embarqué par taille


def _url_key(url: str) -> str:
    """Clé de jointure URL ↔ page visitée : sans schéma, www, query ni slash final.
    Miroir exact de `urlKey()` dans extension/background.js."""
    u = (url or "").strip().lower().split("#")[0].split("?")[0]
    u = re.sub(r"^https?://", "", u)
    u = re.sub(r"^www\.", "", u)
    u = u.rstrip("/")
    # Sur ces boutiques le parfum, donc la teneur, dépend de la variante.
    if u.startswith(("nutrimuscle.com/products/", "amnutrition.fr/products/", "raptornutrition.fr/products/")):
        variant = re.search(r"[?&]variant=(\d+)(?:&|$)", url.lower().split("#")[0])
        if variant:
            return u + "?variant=" + variant[1]
    return u


def _price_stats(points: list, today: str) -> dict:
    """Stats de prix d'une taille. `points` = [(date ISO, prix)] triés par date."""
    # Aujourd'hui compte pour un jour dans chaque fenêtre calendaire.
    def first_day(days):
        return (date.fromisoformat(today) - timedelta(days=days - 1)).isoformat()

    def window(days):
        start = first_day(days)
        return [p for d, p in points if d >= start]

    last30, last90 = window(30), window(90)
    low_date, low = min(points, key=lambda dp: (dp[1], dp[0]))
    # Historique compressé : on ne garde que les jours où le prix change (+ le
    # dernier point), ça suffit pour tracer une courbe en escalier.
    lim = first_day(API_PRICE_DAYS)
    steps = []
    for d, p in points:
        if d >= lim and (not steps or steps[-1][1] != p):
            steps.append([d, p])
    if steps and steps[-1][0] != points[-1][0]:
        steps.append([points[-1][0], points[-1][1]])
    return {
        "min30": min(last30, default=None), "min90": min(last90, default=None),
        "max90": max(last90, default=None),
        "minAll": low, "minAllDate": low_date, "since": points[0][0],
        "history": steps,
    }


def _api_family(it: dict):
    """Groupe de comparaison d'une offre. Pour la whey, la gamme (`_whey_tier`) —
    même règle que le flag `mixed` du comparatif : classer une whey CFM face à
    un isolat de soja (structurellement moins cher au kg de protéine) afficherait
    « 75 % de moins » pour un écart qui n'en est pas un."""
    if it["type"] == "whey":
        return f"whey:{it.get('wheyTier') or 'autre'}"
    return it["type"] if it["type"] in RECO_KIND else None


def generate_api(sites: list) -> Path:
    """Écrit docs/api/v1/prices.json : dernier état de chaque site + stats de prix
    + rang de chaque offre parmi TOUS les sites, au sein de sa famille (même type
    et, pour la whey, même gamme)."""
    today = date.today().isoformat()
    products, offers = {}, []
    meta = {}
    for cfg in sites:
        rows = load_rows(cfg)
        meta[cfg.slug] = {
            "name": cfg.brand, "domain": cfg.site_domain,
            "dashboard": cfg.dashboard_docs, "reco": cfg.reco_docs,
            "lastScrape": max((str(r["Date"]) for r in rows if r.get("Date")), default=None),
        }
        points = defaultdict(list)
        for r in rows:
            if r.get("Prix (€)") is not None and r.get("Date"):
                points[(str(r.get("Produit", "")), str(r.get("Taille", "")))].append(
                    (str(r["Date"]), r["Prix (€)"]))
        events = _site_events(cfg)
        for it in _recommendation_data(rows):
            pts = sorted(points.get((it["produit"], it["taille"]), []))
            if not pts:
                continue
            kind = it["type"] if it["type"] in RECO_KIND else None
            metric = it.get(RECO_KIND[kind]["metric"]) if kind else None
            key = _url_key(it["url"])
            family = _api_family(it)
            prod = products.setdefault(key, {
                "key": key, "site": cfg.slug, "url": it["url"], "name": it["produit"],
                "type": it["type"], "family": family, "categorie": it["categorie"],
                "tags": sorted(set(it["sweeteners"] + it["wheyTypes"] + it["typeTags"])),
                "badges": it.get("badges", []), "sizes": [],
                # Composition : permet à l'extension de recalculer le coût réel
                # avec le prix et la taille AFFICHÉS sur la page (promo du
                # moment, taille choisie), pas seulement ceux du dernier relevé.
                "nutri": {"prot": it.get("prot"), "epa": it.get("epa"), "dha": it.get("dha")},
                "ranked": kind != "whey" or it["categorie"] == "Whey",
            })
            offer = {
                "size": it["taille"], "price": it["prix"], "metric": metric, "url": it["url"],
                "stale": it["date"] != today,
                "limited": it["limited"] and it["date"] == today,
                "inStock": it.get("en_stock") is True and it["date"] == today, "date": pts[-1][0],
                "rank": None, "of": None, **_price_stats(pts, today),
                # Temps fort promo en cours (sinon None) : l'extension recalcule
                # l'écart avec le prix affiché, à partir de `ref`.
                "promo": _promo_check([{"date": d, "prix": p} for d, p in pts], events),
            }
            prod["sizes"].append(offer)
            # Classement : même type, en stock, et pour la whey uniquement la
            # catégorie Whey (≥70 %) — sinon une crème de riz protéinée se
            # retrouve classée face aux isolats.
            if (metric is not None and (offer["inStock"] or offer["limited"])
                    and (kind != "whey" or it["categorie"] == "Whey")):
                offers.append((family, metric, offer, prod))

    best, ranking = {}, {}
    for family in sorted({o[0] for o in offers}):
        pool = sorted((o for o in offers if o[0] == family), key=lambda o: o[1])
        # Comme liveRank dans l'extension : 1 + nombre d'offres moins chères.
        rank = 1
        for i, (_, metric, offer, _) in enumerate(pool):
            if i and metric != pool[i - 1][1]:
                rank = i + 1
            offer["rank"], offer["of"] = rank, len(pool)
        # Toutes les offres classées, pour recalculer un rang « en direct »
        # côté extension : [coût réel, clé produit, taille].
        ranking[family] = [[m, prod["key"], offer["size"]] for _, m, offer, prod in pool]
        best[family] = [
            {"key": prod["key"], "site": prod["site"], "url": offer["url"], "name": prod["name"],
             "size": offer["size"], "price": offer["price"], "metric": m, "limited": offer["limited"]}
            for _, m, offer, prod in pool[:5]
        ]

    payload = {
        "version": 1,
        "generated": today,
        "sites": meta,
        "metrics": {k: {"label": v["label"], "unit": v["unit"], "decimals": v["d"]}
                    for k, v in RECO_KIND.items()},
        "families": {
            **{f"whey:{k}": f"protéines de gamme {v}" for k, v in _WHEY_TIER_LABEL.items()},
            "whey:vegan": "protéines végétales",
            "omega3": "oméga-3", "creatine": "créatines",
        },
        "best": best,
        "ranking": ranking,
        "products": sorted(products.values(), key=lambda p: p["key"]),
    }
    out = DOCS_DIR / API_DOCS
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"API : {out} ({len(products)} produits)")
    return out


# ── Santé des relevés (CI) ────────────────────────────────────────────────────
# Le sanity check ci-dessous protège l'historique (il refuse d'écrire un relevé
# effondré). Celui-ci sert à PRÉVENIR : lancé en fin de workflow, il fait échouer
# le job — donc envoie un email GitHub — quand un site n'a rien relevé
# aujourd'hui ou nettement moins de produits que d'habitude. Sans lui, un blocage
# Cloudflare pouvait passer des semaines inaperçu.
HEALTH_MIN_RATIO = 0.75   # sous 75 % de la médiane des 7 derniers relevés → alerte
HEALTH_LOOKBACK = 7


def health_report(sites: list, today: str = None) -> tuple:
    """Renvoie (ok, lignes markdown) pour le relevé du jour de chaque site."""
    today = today or date.today().isoformat()
    ok = True
    lines = ["| Site | Produits aujourd'hui | Médiane 7 j | Statut |", "|---|---|---|---|"]
    for cfg in sites:
        counts = _products_per_date(cfg)
        prev = sorted(d for d in counts if d < today)[-HEALTH_LOOKBACK:]
        median = sorted(counts[d] for d in prev)[len(prev) // 2] if prev else None
        n = counts.get(today, 0)
        if n == 0:
            status, ok = "❌ aucun relevé aujourd'hui", False
        elif median and n < median * HEALTH_MIN_RATIO:
            status, ok = f"❌ chute ({n / median:.0%} de la médiane)", False
        else:
            status = "✅"
        lines.append(f"| {cfg.brand} | {n} | {median if median is not None else '—'} | {status} |")
    return ok, lines


# ── Sanity check pré-commit ───────────────────────────────────────────────────
# Cause racine : Cloudflare peut bloquer le scrape en cours d'exécution, ce qui
# produit des rows avec `name="Sorry, you have been blocked"` et `price=None`.
# Sans check, ces rows sont appendées et committées comme si c'était un snapshot
# valide — créant 10 commits vides du 2026-05-08 au 2026-05-17.
#
# Le check filtre ces rows AVANT append_rows, puis compare le nb de produits
# uniques avec la dernière date connue. Si chute > 50% → exit non-zéro pour
# que le workflow GitHub Actions ne commit pas.

BLOCKED_NAME_RE = re.compile(r'sorry,?\s*you\s*have\s*been\s*blocked|attention\s*required|cloudflare', re.IGNORECASE)
SANITY_MIN_RATIO = 0.5  # Min 50% des produits de la dernière date pour valider


def _is_blocked_row(row: dict) -> bool:
    name = (row.get("name") or "").strip()
    if not name:
        return False
    return bool(BLOCKED_NAME_RE.search(name))


def _last_date_product_count(cfg: "SiteConfig" = HSN_CFG) -> tuple:
    """Renvoie (date, nb_produits_uniques) de la dernière date de l'historique.
    Renvoie (None, 0) si l'historique n'existe pas ou est vide."""
    counts = _products_per_date(cfg)
    if not counts:
        return None, 0
    last_date = max(counts)
    return last_date, counts[last_date]


def _products_per_date(cfg: "SiteConfig") -> dict:
    """{date ISO: nb de produits uniques relevés ce jour-là}."""
    by_date = {}
    for rec in _read_csv(cfg.prices_path):
        if rec.get("Date"):
            by_date.setdefault(rec["Date"], set()).add(rec.get("Produit") or "")
    return {d: len(v) for d, v in by_date.items()}


def sanity_check_rows(rows: list, cfg: "SiteConfig" = HSN_CFG) -> tuple:
    """Filtre les rows blocked et vérifie qu'on a un snapshot crédible.
    Renvoie (rows_filtered, ok, raison). `ok=False` → le caller doit exit non-zéro."""
    n_in = len(rows)
    blocked = [r for r in rows if _is_blocked_row(r)]
    clean = [r for r in rows if not _is_blocked_row(r)]
    n_blocked = len(blocked)
    n_clean = len(clean)

    if n_blocked:
        print(f"  [sanity] {n_blocked}/{n_in} rows blocked (Cloudflare) — filtrées")
        log_error("(sanity)", f"{n_blocked} rows blocked (sur {n_in}) ignorées avant append", cfg)

    if n_clean == 0:
        return clean, False, "aucune row valide après filtrage des blocked"

    n_products_today = len(set(r.get("name", "") for r in clean if r.get("name")))
    last_date, n_products_last = _last_date_product_count(cfg)

    if last_date and last_date == date.today().isoformat():
        # Re-run du même jour : pas de comparaison utile (on s'auto-comparerait)
        return clean, True, f"OK ({n_products_today} produits uniques, re-run du jour)"

    if n_products_last == 0:
        return clean, True, f"OK ({n_products_today} produits, pas d'historique pour comparer)"

    ratio = n_products_today / n_products_last
    if ratio < SANITY_MIN_RATIO:
        return clean, False, (
            f"chute brutale : {n_products_today} produits aujourd'hui vs "
            f"{n_products_last} le {last_date} (ratio {ratio:.0%} < {SANITY_MIN_RATIO:.0%})"
        )
    return clean, True, f"OK ({n_products_today} produits vs {n_products_last} le {last_date}, ratio {ratio:.0%})"


# ── Main ──────────────────────────────────────────────────────────────────────
async def main():
    print(f"\n{'='*62}")
    print(f"  HSN Whey Tracker — {datetime.now().strftime('%d/%m/%Y %H:%M')}")
    print(f"{'='*62}")

    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chromium")
        page = await catalogue_page(browser, hsn=True)
        print("\nCollecte des URLs produits...")
        product_urls = await get_product_urls(page, CATEGORY_URLS)
        # Inclure les URLs supplémentaires + oméga-3 + créatine (déduplication)
        seen = {u.split("?")[0].rstrip("/") for u in product_urls}
        for u in EXTRA_URLS + OMEGA3_URLS + CREATINE_URLS:
            if u.split("?")[0].rstrip("/") not in seen:
                product_urls.append(u)
                seen.add(u.split("?")[0].rstrip("/"))
        print(f"\n  {len(product_urls)} produits uniques\n")
        all_rows = []
        for idx, url in enumerate(product_urls, 1):
            print(f"[{idx:02d}/{len(product_urls)}] {url.split('/')[-1]}")
            rows = await scrape_product(page, url)
            if not rows:
                log_error(url, "Aucun format relevé")
            all_rows.extend(rows)
        await browser.close()

    # ── Sanity check : filtre les rows blocked + valide vs la veille ────────
    clean_rows, ok, reason = sanity_check_rows(all_rows)
    print(f"\n[sanity] {reason}")
    if not ok:
        # Override possible via env var (utile pour re-jouer manuellement après incident)
        if os.environ.get("SANITY_SKIP") == "1":
            print("  [sanity] SANITY_SKIP=1 → on passe outre et on écrit quand même")
        else:
            log_error("(sanity)", f"REFUS commit : {reason}")
            print("  Refus d'append/commit. Override : SANITY_SKIP=1 python hsn_tracker.py")
            sys.exit(1)

    if clean_rows:
        print(f"\nEnregistrement de {len(clean_rows)} lignes...")
        append_rows(clean_rows)
        print(f"Historique OK : {HSN_CFG.prices_path}")
        print("Generation du dashboard HTML...")
        generate_dashboard()
        print(f"Termine ! {len(clean_rows)} entrees pour le {date.today().isoformat()}")
    else:
        print("Aucune donnee collectee.")

    return clean_rows


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except MerchantRefused as error:
        reason = str(error) if str(error) in ("HTTP 403", "HTTP 429") else "page de refus"
        message = f"HSN · {reason}, aucun prix écrit"
        print(message)
        if os.getenv("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
                print(message, file=summary)
        sys.exit(3)
