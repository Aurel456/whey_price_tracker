"""Guide d'achat sur la créatine et la portée des garanties."""

BODY = """<h2>Deux pots de 500 g, une même molécule</h2>
<p>Imagine deux pots de créatine monohydrate nature dans la même boutique. L’un porte la marque Creapure®, l’autre indique « 200 mesh ». Le premier te renseigne sur l’origine de l’ingrédient, le second sur la finesse de la poudre. Pour savoir ce que coûte cette différence, commençons par regarder le prix à poids égal.</p>
<!--PRICES-->
<h2>Dix fois le prix, vraiment ?</h2>
<p>Le <strong>29 juillet 2026</strong>, nos relevés montrent un écart de <strong>1 à 10,42</strong>. D’un côté, HSN vendait son monohydrate 200 mesh à 13,43 € le kilo. De l’autre, MyProtein proposait THE Creatine Creapure® à 34,99 € les 250 g, soit 139,96 €/kg.</p>
<p>Gardons la date, mais fixons le format à 1 kg et restons chez HSN. Le pot Excell Creapure® coûtait 51,13 €, soit <strong>3,81 fois</strong> le prix du 200 mesh. La marque de l’ingrédient, le conditionnement, le vendeur et les promotions peuvent tous peser dans le prix. Ces relevés ne permettent pas d’attribuer l’écart à la seule marque Creapure®.</p>
<p><a href="api/v1/history.sqlite" download>Télécharger l’historique des prix (SQLite)</a></p>

<h2>Pourquoi le monohydrate sert de référence</h2>
<p>Lors de séries courtes et intenses, la phosphocréatine aide les muscles à renouveler rapidement leur réserve d’ATP, leur source d’énergie immédiate. La créatine a surtout fait ses preuves pour répéter ce type d’effort avec de courtes récupérations. Le monohydrate est la forme la plus étudiée. Les données disponibles ne démontrent pas d’avantage systématique des formes plus coûteuses, comme la créatine tamponnée. [1]</p>
<aside><strong>Un détail qui change le calcul.</strong> Le monohydrate pur contient environ 88 % de créatine en masse. Le reste correspond à l’eau liée dans le cristal. Ainsi, 5 g de monohydrate apportent environ 4,4 g de créatine. Cette conversion sert à lire les étiquettes. Elle ne constitue pas un conseil de prise. [1]</aside>

<h2>Que paies-tu avec Creapure® ?</h2>
<p>Alzchem déclare fabriquer ce monohydrate en Allemagne et analyser chaque lot de matière première. Son code QS à six chiffres permet de vérifier qu’un produit appartient au réseau de partenaires. Pour connaître les résultats du pot que tu achètes, demande aussi le bulletin d’analyse du lot conditionné. [2] [3]</p>
<p>Si l’offre moins chère fournit des analyses comparables et une origine vérifiable, ces éléments peuvent suffire à guider ton choix. Si la traçabilité reste floue, tu peux préférer payer davantage pour des garanties documentées.</p>

<h3>Deux idées reçues à vérifier</h3>
<details><summary>« Si mon poids augmente, j’ai gagné autant de muscle. »</summary>
<p>La créatine peut augmenter la quantité d’eau retenue par le corps. La balance seule ne permet donc pas de chiffrer un gain de tissu musculaire. [1]</p></details>
<details><summary>« Le logo me protège en compétition. »</summary>
<p>L’AFLD distingue la norme volontaire NF EN 17444, qui porte sur la prévention des contaminations par des substances interdites, et les programmes d’analyse. Vérifie la référence couverte et le lot quand le programme le permet. Même avec ces précautions, un risque subsiste. [4]</p></details>"""

SOURCES = [
    ("NIH, créatine et performance sportive", "https://ods.od.nih.gov/factsheets/ExerciseAndAthleticPerformance-HealthProfessional/"),
    ("Creapure®, vérification du code QS par le fabricant", "https://www.creapure.com/en/creapure/the-creapure-quality-seal/"),
    ("Alzchem, fabrication et contrôles annoncés par la marque", "https://www.creapure.com/sites/default/files/creapure_brochure_eng_versendung.pdf#page=13"),
    ("Agence française de lutte contre le dopage, les compléments alimentaires", "https://www.afld.fr/la-lutte-antidopage/education-et-prevention/les-complements-alimentaires/"),
]
