"""Lecture des prix et des compositions de deux références HSN."""

BODY = """
<h2>Combien coûte la même quantité de protéines ?</h2>
<p>Deux sachets de 2 kg, l’un de soja, l’autre de whey. Lequel permet de préparer le plus de portions de 30 g de protéines ? Dans le relevé HSN du 26 décembre 2026, le soja prend l’avantage sur les deux tableaux. Le sachet coûte moins cher et chaque cuillère de même poids apporte davantage de protéines.</p>
<!--PRICES-->
<p>Le calcul tient sur une étiquette. À 87 % de protéines, 2 kg de poudre en apportent 1,74 kg. À 74 %, le même format en fournit 1,48 kg. Cela représente environ <strong>58 portions contre 49</strong> pour un apport identique de 30 g. C’est une unité de comparaison, chacun a ses propres besoins.</p>

<h2>Pourquoi un tel écart en rayon ?</h2>
<p>La graine de soja fournit à la fois de l’huile et une fraction riche en protéines. Pour fabriquer un isolat, les industriels partent de soja dégraissé, extraient les protéines puis retirent l’essentiel des fibres et des sucres. Plusieurs débouchés permettent ainsi de valoriser une même récolte. [1]</p>
<p>La whey classique vient souvent du liquide qui reste après la fabrication du fromage. Ce petit-lait contient beaucoup d’eau. Les usines le filtrent sur des membranes, le concentrent et le sèchent pour obtenir une poudre. La quantité disponible dépend donc aussi de la production fromagère et des capacités de filtration. Les fabricants de yaourts et d’autres produits laitiers achètent eux aussi ces protéines. [2]</p>
<aside><strong>Le prix raconte une partie de l’histoire.</strong> Une promotion peut creuser l’écart en une journée. Pour savoir si l’avantage dure, ouvre les courbes HSN et compare plusieurs semaines au même format. Nos relevés mesurent des prix de vente. Ils ne permettent pas d’isoler la part des matières premières, du marketing ou de la marge.</aside>

<h2>Les mêmes acides aminés, dans quelles proportions ?</h2>
<p>Le soja et la whey fournissent les neuf acides aminés indispensables que le corps doit trouver dans l’alimentation. La whey apporte généralement plus de leucine par gramme de protéines. Cet acide aminé participe au déclenchement de la fabrication des protéines musculaires. Le soja est aussi moins riche en méthionine, un autre acide aminé indispensable. [3]</p>
<h3>Un exemple avec les deux sachets</h3>
<p>Le 26 décembre 2026, les fiches HSN de l’isolat de soja 2.0 et d’Evowhey Protein indiquaient respectivement 7,084 g et 8,174 g de leucine pour 100 g de poudre. Pour comparer à apport protéique égal, on divise ces chiffres par 87 et 74, puis on multiplie par 30.</p>
<ul>
<li><strong>Soja</strong> · 34,5 g de poudre apportent 30 g de protéines et environ 2,44 g de leucine.</li>
<li><strong>Whey</strong> · 40,5 g de poudre apportent 30 g de protéines et environ 3,31 g de leucine.</li>
</ul>
<p>Ces valeurs dépendent de la recette. Vérifie aussi si le fabricant publie son profil pour 100 g de poudre ou pour 100 g de protéines.</p>

<h2>Deux idées reçues à examiner</h2>
<details open><summary>« Avec du soja, on prend moins de muscle »</summary>
<p>Dans un essai de douze semaines chez de jeunes adultes débutant la musculation, les chercheurs ont ajusté les portions pour égaliser la leucine. Ils ont utilisé 26 g d’isolat de soja contre 19 g d’isolat de whey. Ils n’ont observé aucune différence statistiquement significative entre les groupes pour les gains de masse maigre et de force. Ces résultats concernent ce protocole précis. Ils ne garantissent pas qu’une même dose de chaque poudre donnera toujours le même résultat. [4]</p></details>
<details><summary>« Le soja fait baisser la testostérone »</summary>
<p>Une synthèse de 41 études cliniques chez l’homme adulte ne retrouve pas d’effet significatif du soja ou de ses isoflavones sur la testostérone totale ou libre. [5]</p>
<p>L’Anses examine une question plus large, celle des risques liés à une exposition excessive aux isoflavones. En 2025, elle a recommandé d’éviter les aliments à base de soja en restauration collective. La teneur varie selon les produits. Si tu consommes plusieurs aliments au soja chaque jour, diversifie tes sources et demande au fabricant la teneur de ta poudre en isoflavones. Le pourcentage de protéines ne permet pas de la déduire. [6]</p></details>
"""

SOURCES = [
    ("FAO · Transformation du soja et fabrication des isolats, p. 45",
     "https://www.fao.org/fileadmin/user_upload/inpho/docs/Post_Harvest_Compendium_-_SOYBEAN.pdf#page=45"),
    ("USDA · Production et usages du concentré de lactosérum",
     "https://www.ams.usda.gov/sites/default/files/media/Whey%20Protein%20Concentrate%20TR.pdf"),
    ("Gorissen et coll. (2018) · Profils en acides aminés de protéines commerciales",
     "https://link.springer.com/article/10.1007/s00726-018-2640-5"),
    ("Lynch et coll. (2020) · Essai randomisé comparant soja et whey à leucine égale",
     "https://pubmed.ncbi.nlm.nih.gov/32486007/"),
    ("Reed et coll. (2021) · Méta-analyse sur le soja et les hormones sexuelles masculines",
     "https://pubmed.ncbi.nlm.nih.gov/33383165/"),
    ("Anses (2025) · Isoflavones et restauration collective",
     "https://www.anses.fr/fr/actualite/eviter-isoflavones-menus-restaurations-collectives"),
]
