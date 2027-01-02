# Vrai Prix — comparateur de nutrition sportive

Relève chaque jour les prix de la nutrition sportive sur [HSNstore.fr](https://www.hsnstore.fr), [MyProtein](https://fr.myprotein.com), Nutripure, Nutrimuscle, ESN, Bulk, Decathlon, KRC Nutrition, Raptor Nutrition, Protéalpes et AM Nutrition, calcule le **coût réel** (€/kg de protéine, €/g d'EPA+DHA, €/kg de créatine) et publie un site comparatif, des dashboards et une API utilisée par une extension navigateur. Couvre **whey & protéines**, **oméga-3** et **créatine**.

- Site : [aurel456.github.io/whey_price_tracker](https://aurel456.github.io/whey_price_tracker/)
- Repo : [github.com/Aurel456/whey_price_tracker](https://github.com/Aurel456/whey_price_tracker)

```text
Workers Free (12 h, Paris) → D1 → GitHub Actions (12 h 17, Paris)
  hsn_tracker.py ─┐                       ┌─ docs/index.html          accueil comparatif
                  ├─► data/*.csv ─► build.py ─┼─ docs/{hsn,myprotein,nutripure}.html  recommandations
  nutripure_…py ──┤
  myprotein_…py ──┘   (versionné)          ├─ docs/*dashboard.html     dashboards
                                          └─ docs/api/v1/prices.json  ─► extension/
```

## Guides illustrés

Ouvre `docs/guides.html` après `python build.py`. Chaque fichier éditorial `guide_*.py` contient le corps de l’article et ses sources. Les illustrations SVG se trouvent dans `guide_art.py`. Le générateur `guides.py` calcule les comparaisons HSN à partir des journées communes avec prix et stock. Les encadrés de prix sont recalculés à chaque génération. Les chiffres de marché et les exemples historiques datés sont des repères éditoriaux à réviser avec leurs sources.

## Fonctionnement

1. Parcourt les catégories de whey et protéines pour collecter les URLs produits, plus les listes fixes `OMEGA3_URLS` et `CREATINE_URLS`
2. Visite les produits successivement par marchand et récupère :
   - Déclinaisons (tailles ou nombre de capsules), prix, portions, DDM
   - Valeurs nutritionnelles (whey : per 100g ; oméga/créatine : per dose ou capsule)
   - Profil des 18 acides aminés (whey)
   - **EPA / DHA en mg par capsule** (oméga-3)
   - **Quantité de créatine par dose** (créatine)
   - Liste d'ingrédients
3. Détecte le **type de produit** depuis l'URL (`whey` / `omega3` / `creatine`) et calcule des métriques de coût adaptées :
   - **Whey** : €/kg de protéine pure, €/30g protéine, €/3g leucine (seuil anabolique)
   - **Oméga-3** : €/g d'EPA+DHA combinés (basé sur capsules × mg/cap)
   - **Créatine** : €/kg de poudre de créatine
4. Classe les whey en **catégorie** selon leur taux de protéines : Whey (≥70%), Aliments enrichis (30–70%), Autres (<30%)
5. Détecte automatiquement depuis le nom + ingrédients :
   - **Édulcorants** : sans édulcorant, stévia, sucralose, acésulfame-K, aspartame
   - **Type whey** : isolat CFM, hydrolysat, concentré, native, caséine, végétal, mix
   - **Type oméga** : forme TG / EE, certification IFOS
   - **Type créatine** : Creapure®, monohydrate, mesh 100/200/500
6. Ajoute les données du jour dans `data/hsn_prices.csv` (+ les fiches produit dans `data/hsn_products.csv`) puis génère `docs/dashboard.html` (onglets Whey / Oméga-3 / Créatine, graphiques Chart.js, tendances, badge deal)

Les variantes "Monodose" et "Pack" sont automatiquement exclues.

## Utilisation

```bash
# Installation (env conda du projet, cf. AGENTS.md)
pip install -r requirements.txt -r requirements-dev.txt
python -m playwright install chromium

python hsn_tracker.py         # relevé HSN       → data/hsn_*.csv
python myprotein_tracker.py   # relevé MyProtein → data/myprotein_*.csv
python nutripure_tracker.py   # trois formats par défaut, nécessite curl
python build.py               # régénère tout docs/ depuis data/ (sans scraper)
python build.py --health      # bilan du relevé du jour (exit 1 si anomalie)
python build.py --excel       # exporte l'historique en .xlsx dans exports/
python -m pytest              # tests (parsing, stockage, API)
```

Ouvrir `docs/index.html` en local fonctionne tel quel (liens relatifs).

## Fichiers

| Fichier | Rôle | Versionné |
| ------ | --- | --- |
| `hsn_tracker.py` | Scraping HSN + couche partagée (stockage, dashboard, reco, comparatif, API) | ✓ |
| `myprotein_tracker.py` | Scraping MyProtein | ✓ |
| `build.py` | Régénère le site complet, bilan de santé, export Excel | ✓ |
| `data/<site>_prices.csv` | Historique des prix : une ligne par (jour, produit, taille) | ✓ |
| `data/<site>_products.csv` | Fiche produit par URL (ingrédients, profil AA…) | ✓ |
| `extension/` | Extension navigateur « Vrai prix » | ✓ |
| `tests/` | Tests pytest | ✓ |
| `docs/` | Site généré (accueil, recos, dashboards, `api/v1/prices.json`) | ✗ (publié par la CI) |
| `exports/` | Exports `.xlsx` à la demande | ✗ |
| `descriptions.json` | Descriptions courtes / mots-clés des produits (optionnel) | ✓ |
| `tags.json` | Labels persos + notes par produit (édité depuis le dashboard) | ✓ |

Seul `data/` est versionné : chaque relevé ajoute quelques Ko de lignes CSV, donc l'historique git reste léger (avant 2026-11, l'Excel binaire et les pages HTML de 2 Mo étaient recommittés chaque jour, soit environ 1 Mo de plus par jour pour le dépôt).

## Automatisation (GitHub Actions)

KRC rouvre les commandes à midi et les suspend lorsque la capacité quotidienne est atteinte. Le lancement est prévu peu après midi, avec ajustement automatique à l’heure d’été et d’hiver. GitHub peut retarder le démarrage. Le statut « Vente limitée » conserve les références KRC disponibles dans le classement même en mode catalogue. Les ruptures produit restent exclues.

`.github/workflows/track-prices.yml`, tous les jours à 12 h 17 (heure de Paris) :

1. lance MyProtein, importe les catalogues Cloudflare prévus ce jour avec secours Python et vérifie les marchands intermittents via `daily.py`
2. `python build.py` reconstruit `docs/` ;
3. committe `data/` ;
4. publie `docs/` sur GitHub Pages (source « GitHub Actions » dans Settings → Pages) ;
5. signale les erreurs de collecte et les chutes anormales de couverture dans le bilan GitHub.

HSN est vérifié chaque jour sur GitHub Actions. `hsn_catalogue.py` lit directement les URL du dernier relevé complet et les variantes du produit principal. La découverte de nouvelles références reste manuelle. Les valeurs nutritionnelles sont celles du tableau de la fiche et peuvent varier selon le parfum. Un refus coupe la collecte HSN pour la journée et apparaît dans le bilan. Nutripure, Nutrimuscle, Decathlon et Protéalpes repassent en collecte quotidienne dès un relevé valide. Après un refus d’accès, le prochain essai est inscrit dans `data/collection_pauses.csv` à sept jours. Une nouvelle interruption après rétablissement déclenche une alerte, les refus répétés pendant la pause restent visibles dans le résumé. Une erreur technique reste bloquante pour le bilan. KRC Nutrition, Raptor Nutrition et AM Nutrition sont relevés le lundi à partir de midi, heure de Paris. Le secours Python suit le même calendrier. Le contrôle quotidien vérifie la présence d’un relevé complet depuis lundi. MyProtein, Bulk et ESN gardent leur cadence quotidienne. Les prix de la veille ne sont jamais recopiés au jour courant.

Un push qui modifie le code de génération republie le site sans re-scraper. `tests.yml` lance pytest à chaque push.

## Extension navigateur « Vrai prix »

Une bulle **déplaçable** (glisser par l'en-tête ou la pastille, position mémorisée) avec trois onglets :

- **Ce produit** (fiche suivie chez les onze marchands, avec variante identifiée si nécessaire) :
  - **« Ta sélection »** suit la taille et le prix affichés sur la page, et recalcule en direct le coût réel et le classement ;
  - pour chaque taille : coût réel, **classement** parmi les références comparables tous sites confondus, prix comparé à son **plus bas sur 90 jours** ;
  - la **référence la moins chère de la même famille**. Une whey CFM est comparée aux CFM, jamais à un isolat de soja.
- **Mes produits** : les fiches suivies que tu as ouvertes, d'une page et d'un onglet à l'autre, avec la sélection vue et le meilleur coût réel du jour. Classées au coût réel quand on filtre par type.
- **Conseiller** : les meilleures offres au coût réel selon tes filtres (type, site, gamme, sans édulcorant, en stock, budget par pot), et **« Demander à l'IA »**.

L'extension lit `api/v1/prices.json` sur GitHub Pages (mis en cache 1 h). La mémoire reste dans le stockage local du navigateur. Rien n'est envoyé ailleurs, **sauf** quand tu cliques sur « Demander à l'IA » : la question, les filtres, les offres candidates et les produits vus partent alors au serveur LLM configuré.

**Assistant IA** : clic droit sur l'icône → *Options* (ou `about:addons` → Vrai prix → Options). Colle ta clé Groq (ou celle de tout serveur compatible OpenAI), puis *Tester* pour lister les modèles. La clé reste dans le navigateur. **Ne jamais la mettre dans le code** : `.env` est ignoré par git, et une clé placée dans l'extension ou sur le site serait lisible par tous.

Installation en local :

- **Chrome / Edge / Brave** : `chrome://extensions` → activer le *Mode développeur* → *Charger l'extension non empaquetée* → choisir le dossier `extension/`.
- **Firefox 140+** : `about:debugging#/runtime/this-firefox` → *Charger un module complémentaire temporaire* → choisir `extension/manifest.json`.

Le format de l'API est versionné (`v1`) : ne renommer aucun champ sans publier un `v2/` à côté, car les extensions installées ne se mettent pas à jour en même temps que le site.

## Dashboard

Le dashboard HTML affiche :

- **Onglets en haut** : *Whey & protéines*, *Oméga-3*, *Créatine*, *Global*. Le compteur entre parenthèses indique le nombre de produits chargés ; les onglets vides sont grisés et invitent à lancer le scraper. Chaque onglet a son propre jeu de colonnes, métriques et filtres. L'onglet *Global* agrège les 3 types avec une colonne Type (badge coloré) et ses propres cartes consolidées (nb DEALs / Ruptures / top de chaque catégorie).
- **Cartes récapitulatives** adaptées à l'onglet : meilleur €/kg protéine sur whey, meilleur €/g EPA+DHA sur oméga-3, meilleur €/kg créatine sur créatine.
- **Filtre Catégorie** (whey uniquement) : *Whey ≥70%* / *Aliments enrichis 30–70%* / *Autres <30%*. N'apparaît pas sur les autres onglets.
- **Filtres** : taille, plus :
  - *Whey* : édulcorants (Sans édulcorant, Stévia, Sucralose, Acésulfame-K, Aspartame), type protéine (Isolat CFM, Hydrolysat, Concentré, Native, Caséine, Végétal, Isolat).
  - *Oméga-3* : forme (Triglycéride TG, Ester éthylique EE, IFOS certifié).
  - *Créatine* : type (Creapure®, Monohydrate, 100/200/500 mesh).
- **Bascule ET / OU** par groupe de filtres : chaque rangée à puces a un chip "OU/ET" en tête pour combiner les choix en intersection ou en union (par défaut OU). Les groupes restent en ET entre eux.
- **Filtres labels persos** : chaque label saisi dans le dashboard devient un filtre cliquable, avec le même toggle ET/OU.
- **Recherche** par nom de produit (et note libre) et **tri** par n'importe quelle colonne. La sort key par défaut s'adapte au tab.
- **Graphiques** : 3 barres sur whey (€/kg prot, €/30g prot, €/kg produit), 1 barre sur oméga-3 (€/g EPA+DHA) et créatine (€/kg créatine). Sur *Global*, le bar chart principal est masqué (mélange non pertinent).
- **Tendance historique adaptative** : la métrique du graphique d'évolution s'adapte au tab — €/kg protéine (whey), €/g EPA+DHA (oméga), €/kg créatine (créatine), prix nominal (global). Le bouton **🔥 Tous les DEALs** sélectionne automatiquement toutes les courbes flagées DEAL du tab courant (limité à 8).
- **Colonne `g EPA+DHA / pack`** sur l'onglet oméga-3 : quantité totale d'EPA+DHA fournie par le pack (capsules × (EPA+DHA mg/cap) / 1000).
- **Badge Deal** : signale les produits dont le prix actuel est inférieur à leur moyenne historique (-5%).
- **Édition de tags & note** par produit (✏️ sur chaque ligne) : labels persos + note libre, stockés en `localStorage` puis exportables vers `tags.json` via le bouton 📥.
- **Pill ❓ "à classer"** sur les whey sans ingrédients capturés ou sans tag détecté.

## tags.json (annotations utilisateur)

Le dashboard offre un éditeur (✏️ par ligne) pour ajouter des **labels persos** ("favori", "à tester", …) et une **note libre** (goût, observations).

Les modifs sont conservées en `localStorage` côté navigateur (pas de backend). Le bouton **📥 Exporter tags.json** télécharge le fichier fusionné — copie-le à la racine du projet pour le versionner.

Format :

```json
{
  "EVOLATE 2.0 (WHEY ISOLATE CFM)": {
    "labels": ["favori", "isolat-pur"],
    "note": "Goût neutre, ratio top"
  }
}
```

Au prochain `python build.py`, les valeurs de `tags.json` sont relues et injectées dans le dashboard.

## Configuration

Les URLs sont définies directement en haut du script :

| Liste | Type | Rôle |
| ----- | ---- | ---- |
| `CATEGORY_URLS` | whey | Pages catégories à parcourir pour collecter les URLs produits |
| `EXTRA_URLS` | whey | Produits whey à toujours scraper même si non listés en catégorie |
| `OMEGA3_URLS` | oméga-3 | Produits oméga-3 (capsules) — métriques EPA/DHA |
| `CREATINE_URLS` | créatine | Produits créatine (poudre) — métrique €/kg de créatine |

Ajustez-les si la structure du site HSN change ou pour ajouter de nouveaux suivis.

Paramètres ajustables en haut du script :

| Variable | Défaut | Effet |
| ------ | --- | --- |
| `CLICK_WAIT` | `700` | Délai (ms) après sélection d'une taille. À augmenter si certaines tailles renvoient des données vides. |
| `PAGE_TIMEOUT` | `30000` | Timeout (ms) de chargement d'une page. |
| `PROT_MIN_PCT` | `5.0` | Borne basse du sanity check (%). Détecte uniquement les erreurs de parsing (cellule vide, mauvaise unité). NE filtre PAS par catégorie — les Aliments enrichis 30-70% sont légitimes. |
| `PROT_MAX_PCT` | `95.0` | Borne haute du sanity check (%). Au-dessus : erreur loggée. |

## Suivi MyProtein (second site)

En plus de HSN, le projet suit [fr.myprotein.com](https://fr.myprotein.com) via un
script séparé `myprotein_tracker.py`. Il **réutilise toute la couche stockage +
dashboard + recommandations** de `hsn_tracker.py` (via un `SiteConfig` dédié), mais
avec un scraping spécifique à la plateforme THG de MyProtein et des **fichiers de
sortie séparés** :

| Fichier | Rôle |
| ------ | --- |
| `myprotein_tracker.py` | Script MyProtein (scraping + dashboard) |
| `data/myprotein_*.csv` | Historique des prix + fiches produit MyProtein |
| `docs/myprotein-dashboard.html` | Dashboard MyProtein |
| `docs/myprotein.html` | Page recommandations MyProtein |

```bash
python myprotein_tracker.py
```

Particularités :

- **Shortlist de produits clés** définie en haut du script (`PRODUCTS`, avec leur
  type whey/creatine/omega3), extensible. Pas de crawl de catégorie.
- Tailles, prix et **stock** viennent de la `ld+json` `ProductGroup` de la page
  (pas du DOM). Whey : regroupé par **portions** ; créatine : par **poids** ;
  oméga : par **nb de gélules** (cf. AGENTS.md pour le pourquoi).
- MyProtein **ne publie pas de profil d'acides aminés** → la colonne €/3g leucine
  reste vide (les métriques €/kg protéine et €/30g protéine fonctionnent).
- Le workflow GitHub Actions lance les trackers en parallèle puis
  `build.py`, qui régénère l'accueil (comparatif multi-sites) et l'API. C'est le
  seul module qui connaît tous les `SiteConfig`, donc après un tracker lancé
  seul en local, il faut relancer `python build.py` pour mettre l'accueil à jour.

## Catégories

Les produits sont automatiquement classés selon leur taux de protéines pour 100g :

| Catégorie | Taux de protéines |
| ------ | --- |
| Whey | ≥ 70% |
| Aliments enrichis | 30% – 70% (crème de riz, flocons d'avoine protéinés, etc.) |
| Autres | < 30% |

## Versioning (git)

Le projet est suivi sur GitHub. Pour publier des modifications :

```bash
git add hsn_tracker.py README.md       # ou les fichiers modifiés
git commit -m "description du changement"
git push
```

### Filtrer les daily commits du `git log`

Le workflow GitHub Actions ajoute un commit `Daily price update — YYYY-MM-DD` chaque jour, ce qui noie les vrais commits "code" dans le log. Un alias git local filtre ces commits automatiques :

```bash
git config --local alias.dev-log "log --invert-grep --grep=^Daily --oneline"
git dev-log -20   # → uniquement les commits "code", sans les daily updates
```

L'alias est local au repo (déjà installé sur ta machine). À refaire après un clone.

## Automatisation cloud (GitHub Actions)

Un workflow [.github/workflows/track-prices.yml](.github/workflows/track-prices.yml) tourne tous les jours à 12 h 17 (heure de Paris) sur les serveurs GitHub. Il :

1. Installe Python + Playwright Chromium (avec cache pour aller plus vite)
2. Lance les collectes prévues et les contrôles de reprise
3. Commit + push les nouveaux prix dans le repo

**Avantages** : tracking continu même PC éteint, et chaque jour de prix devient un commit visible dans l'historique git. Gratuit jusqu'à 2000 minutes/mois.

**Déclenchement manuel** : onglet *Actions* sur GitHub → *Daily price tracking* → *Run workflow*.

## Partage public (GitHub Pages)

Les pages HTML générées sont autonomes (Chart.js via CDN, données injectées, aucun backend). Sur GitHub Pages, **la page d'accueil est le comparatif multi-sites** ; les pages par site sont un cran plus loin, et les dashboards techniques encore après :

- **`docs/index.html`** compare les offres en stock par famille. Les protéines végétales, classiques et natives ou CFM ont des classements distincts. Un écart inférieur à 3 % entre les deux meilleures offres donne une égalité dans le comparatif.
- **`docs/nutripure.html`** et **`docs/nutripure-dashboard.html`** couvrent les formats par défaut de trois références. Le script lit les fiches publiques PrestaShop avec curl. Pour la whey, il utilise la teneur sur matière humide (N × 6,25). Pour les oméga-3, il divise la dose journalière par le nombre de capsules. L’extension reste active sur les fiches HSN et MyProtein.
- **`docs/api/v1/history.sqlite`** contient la table `prices` avec la colonne `site` et les colonnes des CSV de prix. Les CSV restent la source de référence. Le fichier est régénéré par `python build.py` et accompagne les offres de `docs/api/v1/prices.json`.

```sql
SELECT site, MAX(Date) AS dernier_releve, COUNT(*) AS observations
FROM prices GROUP BY site;
```

- **`docs/hsn.html`** / **`docs/myprotein.html`** — la page par site avec le **recommandeur interactif** : le visiteur choisit ses critères (gamme whey *Vegan / Basique / Supérieure*, *sans édulcorant* ; oméga *concentration EPA+DHA ≥ X%* + *IFOS* + *forme TG* ; créatine *Creapure® / Monohydrate*) et obtient en direct le meilleur rapport qualité-prix qui correspond + des alternatives. Plus les bons plans du jour et un guide « comment bien choisir ».
- **`docs/dashboard.html`** / **`docs/myprotein-dashboard.html`** — le dashboard technique complet (tableaux, filtres, graphiques), accessible via le bouton « Explorer toutes les données ».

  > Pour les oméga-3, le critère qualité est **IFOS + concentration ≥ 50 %** (et non un TOTOX chiffré : celui-ci vit dans les rapports IFOS par lot, pas sur les pages produit). IFOS certifie l'oxydation/TOTOX et les contaminants lot par lot — c'est le proxy fiable. Avec ces défauts, la reco sort *ULTRA OMEGA-3 TG (IFOS)* plutôt que l'huile de poisson basique (30 % de concentration).

`generate_dashboard()` (appelé à chaque scrape) régénère dashboard + reco du site ; `generate_comparatif()` régénère l'accueil. **Toutes les pages vivent dans `docs/`** — il n'y a plus de copie à la racine, les liens entre pages étant relatifs, ouvrir `docs/index.html` en local fonctionne tel quel.

Dans *Settings → Pages*, choisir **GitHub Actions**. Le workflow versionne les CSV et publie le contenu généré de `docs/` comme artefact Pages.

**À savoir** :

- Le repo doit être **public** (GitHub Pages gratuit). Le code du scraper devient donc visible.
- Les **tags/notes persos** sont injectés au moment de la génération (depuis `tags.json`) : les visiteurs voient tes annotations mais leurs propres édits restent dans leur navigateur (`localStorage`), sans impact sur ta version.
- Il n'y a plus de copie HTML à la racine du repo : `docs/` est la seule source, ouvrable aussi bien en local que servie par Pages.

## Robustesse

- Sanity check : un produit whey doit avoir entre 5% et 95% de protéines (bornes larges pour ne détecter que les erreurs de parsing — la catégorisation Whey/Aliments enrichis/Autres est gérée séparément), sinon l'erreur est loggée dans `errors.log`
- Logs détaillés des échecs dans `errors.log` (timestamp + URL + raison)
- Les navigateurs réutilisent les scripts en cache et ignorent les images, polices et médias non nécessaires aux prix. Les feuilles de style restent actives.

## Cloudflare Workers et D1

Les CSV restent la référence pour reconstruire le site. GitHub Actions collecte les
prix et publie aussi GitHub Pages pour les extensions installées. Sur Cloudflare,
`vrai-prix` sert les pages statiques et le téléchargement SQLite. Son Worker lit le
catalogue et les journées historiques dans `vrai-prix-prod`. Le catalogue statique
reste disponible si D1 est indisponible. L’en-tête `X-VraiPrix-Source` indique
`d1` ou `static`. Les visiteurs n’ont besoin d’aucun compte.

Le workflow de main utilise `DEPLOY_VRAI_PRIX=true`, `CLOUDFLARE_ACCOUNT_ID` et deux
secrets GitHub. `CLOUDFLARE_API_TOKEN` autorise le déploiement Workers.
`CLOUDFLARE_D1_DEV_TOKEN` porte un nom historique et autorise les opérations D1
sur le compte, y compris en production. La première synchronisation sur main
crée la base de production si elle manque avec une préférence Europe de l’Ouest.
La configuration `cloudflare/remote.toml` est générée et ignorée par Git.
Les déploiements suivants importent uniquement les différences du build Cloudflare.

Après publication, `python cloudflare/verify.py prod` vérifie la page d’accueil,
le catalogue et la dernière journée de chaque marchand. En cas d’échec de ce
contrôle, le workflow republie automatiquement le build statique. Pour exécuter
ce retour manuellement, lancer `python build.py --cloudflare` puis
`npx wrangler@4.177.0 deploy --config wrangler.toml`. Les bases restent intactes.

## Développement D1

La branche de migration publie uniquement l’API de test `vrai-prix-d1-dev`
avec `vrai-prix-dev`. L’identifiant factice de `cloudflare/wrangler.toml` est
réservé à l’émulateur. Depuis la racine du dépôt avec Python 3.12 et Node 24, exécuter :

```bash
python -m pip install -r requirements.txt
python build.py
python d1_export.py
npx wrangler@4.177.0 d1 execute DB --local --config cloudflare/wrangler.toml --file exports/d1.sql
npx wrangler@4.177.0 dev --local --config cloudflare/wrangler.toml --ip 127.0.0.1 --port 8787
```

Dans un autre terminal, `python cloudflare/check.py` compare l’API locale avec
`docs/api/v1/prices.json` et chaque journée avec `docs/api/v1/history.sqlite`.
Les routes acceptent GET et HEAD, ainsi que la revalidation par ETag.

- `/api/v1/prices.json` conserve le format v1 de l’extension.
- `/api/v1/history?site=hsn&date=2026-12-28` fournit les colonnes et les lignes du jour.

Chaque couple marchand et jour est remplacé en une seule écriture si son contenu change.
Les relevés multiples du même format sont conservés dans l’ordre source. Le catalogue
est actualisé en dernier. Les fragments SQL intermédiaires sont exclus de la lecture.
En cas d’interruption, relancer le même import. L’import complet ne supprime pas les
jours absents de la source. Pour vérifier une suppression historique, repartir d’une
base locale vide. Après le premier import, `python d1_export.py --since 2026-12-28`
limite le prochain fichier SQL aux journées à partir de la date incluse et au catalogue.

### Requêtes marchandes

Les neuf catalogues fixes utilisent gzip et les validateurs HTTP proposés par les sites.
Un GET conditionnel économise le transfert et le traitement de la page si le serveur
répond 304. Il compte toujours comme une requête. Le cache local `.cache/vraiprix/`
contient les offres extraites et les validateurs, sans page brute ni cookies. La CI
change de clé lorsque le code Python change. Une réponse 403, 429 ou une erreur
réseau ne permet jamais de réutiliser un prix en cache comme prix du jour.
HSN et MyProtein ont chacun une seule navigation à la fois et arrêtent le relevé
sur refus d’accès. Une indisponibilité persistante nécessite une source autorisée.

### Synchronisation du miroir de développement

Après le build, avec Wrangler 4.177.0 disponible dans le PATH, lancer
`python d1_sync.py` pour initialiser ou actualiser la base locale. Le script compare
les empreintes enregistrées, les nombres de lignes et les tailles en octets, puis
réimporte les documents modifiés, y compris les corrections anciennes. Il vérifie
ensuite ces mêmes métadonnées. Le contrôle intégral du contenu reste assuré par
`cloudflare/check.py` sur l’émulateur. Si une journée existante manque dans le
build, la synchronisation s’arrête avant l’import des prix. Vérifier alors la
version des CSV et reconstruire le site.

Le mode distant `python d1_sync.py --remote-dev` nécessite une base D1 déjà créée
sous le nom exact `vrai-prix-dev`. Son identifiant est résolu via Wrangler dans
le compte configuré. Le mode de développement ne crée aucune base. Le workflow déploie ensuite le Worker de test avec le secret Workers et contrôle ses réponses.
Pour l’activer sur les prochains pushs de code de la branche de migration, définir
la variable GitHub `CLOUDFLARE_ACCOUNT_ID`, un secret dédié `CLOUDFLARE_D1_DEV_TOKEN`
avec accès en lecture et écriture D1 sur le compte concerné, puis la variable
`SYNC_D1_DEV=true`. Remettre cette variable à `false` pour suspendre les imports.
Les tests Python et D1 locaux doivent réussir avant toute synchronisation distante.

### Diagnostic des accès marchands

`python check_merchants.py` teste les fiches configurées de Nutripure, Decathlon,
Nutrimuscle et Protéalpes sans modifier les CSV. Chaque boutique est interrompue
au premier échec. Le diagnostic continue sur les autres et renvoie un code non nul
si un catalogue est incomplet. Sur la branche de migration, GitHub exécute ce
diagnostic séparément quand le script change. Les tests ordinaires restent hors ligne.

### Collecte Workers Free

Le Worker privé `vrai-prix-collecte` traite KRC, Raptor, ESN, Bulk et AM Nutrition.
Un déclencheur UTC couvre les deux décalages de Paris. Seul le créneau de midi
effectue les requêtes, une fiche par minute, KRC en premier. La minute 14 purge
les résultats intermédiaires de plus de 14 jours. La table `vp_collection` de
`vrai-prix-prod` protège contre les doublons. Les pages HTML ne sont pas conservées.
Le collecteur est déployé par `.github/workflows/collector.yml` depuis main.

Le site reste publié par GitHub Actions. Le traitement de 12 h 17 lit les prix
et disponibilités du jour, vérifie les formats et recalcule les coûts avec la
dernière composition connue. Un format inconnu ne reçoit jamais les propriétés
d'un autre. Les nouveaux formats et changements de recette nécessitent une
nouvelle vérification des fiches Python et un redéploiement du collecteur.
Sans données Cloudflare pour une boutique, la collecte Python prend le relais.
Un lot partiel ou refusé ne produit aucune écriture pour cette boutique.
HSN et MyProtein gardent Playwright. Les quatre autres catalogues restent en Python.

Le pilote manuel sur la branche `migration/workers-free` utilise seulement
`vrai-prix-dev`. Son accès temporaire expire après quinze minutes. Les résultats
de test ne sont jamais injectés dans les prix publics. En local, exécuter
`python pilot.py local-live` puis `wrangler deploy --dry-run --config cloudflare/pilot.generated.toml`.
