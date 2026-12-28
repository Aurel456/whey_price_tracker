"""Repères de marché datés, indépendants du relevé de prix quotidien."""

BODY = """
<h2>Qui achète quoi, et où ?</h2>
<p>Quand tu compares deux pots de whey en ligne, tu vois surtout des sachets grand format,
des codes promo et des prix au kilo. Change de rayon et le paysage change aussi.
En France, pour 100 € dépensés en compléments alimentaires en 2025, environ
<strong>55 € passent par les pharmacies</strong> et 11 € par la vente à distance.
La nutrition sportive en ligne ne donne donc qu’un aperçu du secteur. [1]</p>

<h2>France · Le panier des pharmacies</h2>
<p>Synadiet, le syndicat professionnel français du secteur, évalue les ventes à
<strong>3 milliards d’euros en 2025</strong>, en hausse de 2,6 % sur un an.
En pharmacie, trois grandes raisons d’achat ressortent du classement des produits
selon la promesse affichée sur l’emballage. [1]</p>
<ul>
<li><strong>Vitalité et immunité</strong> · 398 millions d’euros.</li>
<li><strong>Stress, humeur et sommeil</strong> · 282 millions d’euros.</li>
<li><strong>Digestion</strong> · 276 millions d’euros.</li>
</ul>
<p>Dans ce circuit, les ventes progressent de 3,7 % en euros et de 1,6 % en volume.
Pourquoi cet écart ? Imagine qu’une partie des acheteurs passe du petit flacon
au grand. Le montant moyen par boîte augmente même si le prix de chaque format
reste stable. Pour savoir si <em>ton</em> produit a augmenté, suis la même
référence au même poids.</p>

<h2>Vente directe ou fabrication française, que paie-t-on ?</h2>
<p><strong>KRC Nutrition</strong> explique vouloir maintenir des prix compétitifs en vendant directement
aux consommateurs. L’entreprise alsacienne dit fabriquer ou conditionner en France la majorité de ses
compléments. Le conditionnement en France ne précise pas à lui seul l’origine du lait. [5]</p>
<p><strong>Raptor Nutrition</strong> revendique pour sa whey un lait entièrement français et une fabrication
des poudres dans les Hauts-de-France. La marque indique que ses fabricants sont certifiés ISO 22000.
Cette norme porte sur la gestion de la sécurité alimentaire. Pour connaître la teneur en métaux lourds
du pot, il faut encore consulter <a href="guide-analyses.html">les résultats du lot</a>. [6]</p>
<p>Pour comparer ces démarches, regarde le coût de 30 g de protéines, l’origine déclarée et les analyses
disponibles. Un prix bas comme un prix élevé ne suffisent pas à établir la pureté d’une poudre.</p>

<h2>Europe · Du chiffre d’affaires aux usages</h2>
<p>Le cabinet Grand View Research estime le marché européen à
<strong>49,4 milliards de dollars en 2025</strong>. Dans son classement par ingrédient,
les vitamines arrivent en tête en valeur. L’Europe couverte par cette étude
commerciale et l’Union européenne sont deux périmètres à distinguer. [2]</p>
<p>En mars 2022, Ipsos a interrogé 13 249 adultes dans 14 pays de l’Union
pour Food Supplements Europe, une organisation du secteur. Parmi les répondants,
88 % déclaraient avoir déjà pris un complément <strong>au moins une fois dans leur vie</strong>.
Une seule cure de vitamine D suffit pour répondre oui. Ce chiffre ne mesure donc
ni l’usage quotidien ni la popularité de la whey. [3]</p>

<h2>Monde · Quelle part pour l’Europe ?</h2>
<p>Pour 2025, Grand View Research estime les ventes mondiales à
<strong>209,5 milliards de dollars</strong>. L’Europe représente ainsi environ
24 % du total selon ce cabinet, contre 36 % pour l’Amérique du Nord.
Ces estimations englobent entre autres les vitamines, les plantes, les minéraux,
les protéines et les acides aminés. [2] [4]</p>
<aside><strong>Peut-on en déduire la part française ?</strong>
Diviser 3 par 49,4 mélangerait euros et dollars. Même après conversion, il
faudrait vérifier que les deux études comptent les mêmes produits, les mêmes
canaux de vente et les taxes de la même façon.</aside>

<h2>Combien coûte vraiment ton panier ?</h2>
<p>Exemple fictif, à teneur en protéines identique. Un sachet de 750 g à 24 €
revient à 32 €/kg. Un pot de 1 kg à 30 € paraît plus avantageux.</p>
<details><summary>Et si le premier est livré gratuitement et le second avec 5 € de port ?</summary>
<p>Le premier reste à 32 €/kg. Le second passe à 35 €/kg livré. Si tu commandes
plusieurs articles, refais le calcul sur l’ensemble du panier. Le
<a href="index.html#compare">comparateur</a> affiche les prix hors livraison
et tient compte de la teneur en protéines de chaque poudre.</p></details>
"""

SOURCES = [
    ("Synadiet · Marché français 2025, circuits et ventes en pharmacie, p. 2–3 (PDF)",
     "https://www.synadiet.org/app/uploads/2026/02/Chiffres-du-marche-2025-vf-1.pdf"),
    ("Grand View Research · Estimation européenne, année de référence 2025",
     "https://www.grandviewresearch.com/horizon/outlook/dietary-supplements-market/europe"),
    ("Ipsos pour Food Supplements Europe · Enquête auprès des consommateurs, mars 2022 (PDF)",
     "https://foodsupplementseurope.org/wp-content/uploads/2022/07/FSE-Consumer_Survey-Ipsos-2022.pdf#page=3"),
    ("Grand View Research · Estimation mondiale, année de référence 2025",
     "https://www.grandviewresearch.com/industry-analysis/dietary-supplements-market-report"),
    ("KRC Nutrition · Vente directe et fabrication", "https://www.krc-nutrition.com/content/4-a-propos-"),
    ("Raptor Nutrition · Engagements qualité et origine du lait", "https://raptornutrition.fr/pages/engagements-qualite"),
]
