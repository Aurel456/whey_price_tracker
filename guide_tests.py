"""Lire un rapport d'essai et comprendre les unités de concentration."""

BODY = """<h2>« Testé en laboratoire »… sur quel lot ?</h2>
<p>Tu trouves un certificat sur la page d’une protéine au chocolat. Il concerne la poudre nature, avant l’ajout de cacao. Ce document renseigne sur un ingrédient. Pour évaluer le mélange que tu consommes, il manque une pièce essentielle, le rapport d’analyse du produit fini dans le bon parfum.</p>
<p>Cette distinction compte pour les métaux lourds. Le cadmium, par exemple, peut s’accumuler dans l’organisme et affecter principalement les reins. L’exposition dépend de l’ensemble de l’alimentation et des quantités consommées au fil du temps. [1]</p>

<h2>Les quatre vérifications qui comptent</h2>
<ul>
<li><strong>Le produit.</strong> Compare le nom, le parfum et le numéro de lot du pot à ceux de l’échantillon. Relève aussi les dates du prélèvement et de l’analyse.</li>
<li><strong>Le laboratoire.</strong> Cherche son nom et son numéro d’accréditation. Pour la norme ISO/IEC 17025, vérifie que la portée publiée couvre bien l’essai sur le type d’aliment concerné. [2]</li>
<li><strong>Les substances recherchées.</strong> Repère les lignes plomb, cadmium et mercure. Une analyse microbiologique ne répond à aucune de ces trois questions.</li>
<li><strong>Les chiffres.</strong> Cherche le résultat, l’unité, la méthode, la limite de quantification et, si elle figure sur le rapport, l’incertitude de mesure. [3]</li>
</ul>

<h2>Du rapport à la portion</h2>
<aside><strong>Exemple fictif.</strong> Un laboratoire mesure 0,20 mg de cadmium par kg de poudre. Cela équivaut à 0,20 microgramme par gramme. Pour une portion de 30 g, le calcul donne 0,20 × 30 = <strong>6 microgrammes de cadmium</strong>.</aside>
<p>Si le bulletin indique plutôt « &lt; 0,05 mg/kg » et précise que 0,05 est sa limite de quantification, la méthode ne permet pas de chiffrer de façon fiable une teneur aussi faible. Écrire « zéro cadmium » serait trompeur. [3]</p>

<h2>Quel seuil appliquer en Europe ?</h2>
<p>Vérifie d’abord la dénomination légale du produit. Une poudre protéinée peut relever d’une autre catégorie que celle des compléments alimentaires. Pour ces derniers, l’annexe I du règlement européen 2023/915 fixe notamment les teneurs maximales suivantes [4].</p>
<ul>
<li><strong>Plomb</strong> · 3,0 mg/kg.</li>
<li><strong>Cadmium</strong> · 1,0 mg/kg en général. Le point 3.2.21.2 prévoit 3,0 mg/kg pour certains compléments composés à au moins 80 % d’algues marines séchées, de leurs dérivés ou de mollusques bivalves séchés.</li>
<li><strong>Mercure</strong> · 0,10 mg/kg.</li>
</ul>
<p>Ces plafonds portent sur la concentration du contaminant dans le produit. Pour apprécier ton exposition totale, il faut aussi tenir compte des portions, de leur fréquence et des autres aliments consommés.</p>
<details><summary>Que demander au service client ?</summary>
<p>« Pouvez-vous m’envoyer le rapport du laboratoire pour le produit fini, parfum […] et lot […], avec les résultats chiffrés pour le plomb, le cadmium et le mercure, les unités et les limites de quantification ? »</p></details>"""

SOURCES = [
    ("EFSA, exposition alimentaire au cadmium et effets sur les reins", "https://www.efsa.europa.eu/fr/news/efsa-sets-lower-tolerable-intake-level-cadmium-food"),
    ("Cofrac, exigences d’accréditation des laboratoires selon la norme ISO/IEC 17025", "https://tools.cofrac.fr/documentation/LAB-REF-02"),
    ("Union européenne, règlement 2016/582 sur les méthodes d’analyse, définition de la LOQ", "https://eur-lex.europa.eu/legal-content/FR/TXT/PDF/?uri=CELEX%3A32016R0582#page=3"),
    ("Union européenne, règlement 2023/915, annexe I, points 3.1.28, 3.2.21 et 3.3.2", "https://eur-lex.europa.eu/eli/reg/2023/915/oj?locale=fr"),
]
