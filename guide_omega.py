"""Lecture d'étiquette avec calculateur indépendant de la sélection du jour."""

BODY = """
<h2>Où sont passés les 700 mg ?</h2>
<p>Imagine une capsule contenant 1 000 mg d’huile de poisson. Au dos, tu lis
180 mg d’EPA et 120 mg de DHA. Ces deux acides gras représentent ensemble 300 mg,
soit 30 % de l’huile. Le reste comprend notamment d’autres acides gras.
La face avant indique le poids d’huile, le tableau donne sa composition. [1]</p>
<p>Commence par chercher la mention « par capsule » ou « par portion ». Quand une portion
contient trois capsules, 900 mg d’EPA et DHA par portion donnent 300 mg par capsule.
Oublier cette division rend le produit trois fois plus avantageux sur le papier.</p>
<p>Sur l’huile de poisson HSN 1 000 mg, une capsule apporte 180 mg d’EPA et 120 mg de DHA.
Les 360 mg et 240 mg indiqués pour deux capsules donnent donc 300 mg au total par capsule.
Compter 600 mg par capsule diviserait à tort le coût au gramme par deux. [4]</p>
<h2>Combien paies-tu le gramme d’EPA et de DHA ?</h2>
<p>Essaie avec ton flacon. Les valeurs de départ sont fictives. Utilise les deux quantités
indiquées pour <strong>la même portion</strong>. Si l’étiquette ne précise pas une teneur,
vérifie-la auprès du fabricant avant de la compter comme nulle.</p>
<form class="calc" onsubmit="return false">
<label>Prix du flacon (€)<input type="number" step="any" min="0.01" value="18" required></label>
<label>Capsules par flacon<input type="number" min="1" value="120" required></label>
<label>Capsules par portion<input type="number" min="1" value="2" required></label>
<label>EPA par portion (mg)<input type="number" step="any" min="0" value="360" required></label>
<label>DHA par portion (mg)<input type="number" step="any" min="0" value="240" required></label>
<output aria-live="polite"></output><button type="reset">Reprendre l’exemple</button>
</form>
<script>
const form = document.querySelector('.calc');
function compute(){
  const [price,count,n,epa,dha] = [...form.querySelectorAll('input')].map(i=>i.valueAsNumber);
  const grams = (epa+dha)*count/n/1000;
  const fr = v => v.toLocaleString('fr-FR',{maximumFractionDigits:3});
  form.querySelector('output').textContent = form.checkValidity() && n<=count && grams>0 && Number.isFinite(grams)
    ? fr(grams)+' g dans le flacon · '+fr(price/grams)+' €/g d’EPA + DHA'
    : 'Vérifie les quantités et le nombre de capsules par portion.';
}
form.oninput=compute;
form.onreset=()=>setTimeout(compute,0);
compute();
</script>
<p>Compare maintenant deux flacons de 120 capsules. À 18 € pour 300 mg par capsule,
tu achètes 36 g au total, soit 0,50 €/g. À 24 € pour 600 mg par capsule, tu obtiens
72 g, soit environ 0,33 €/g. Le second coûte 6 € de plus à la caisse et revient
un tiers moins cher au gramme.</p>
<h2>Trois lignes à chercher dans le rapport du lot</h2>
<ul><li><strong>Composition.</strong> Regarde les quantités mesurées d’EPA et de DHA.
Une huile d’algues peut apporter surtout du DHA. Si tu cherches spécifiquement du DHA,
compare son coût séparément. [1]</li>
<li><strong>Oxydation.</strong> Les indices de peroxyde et d’anisidine renseignent sur
différents produits de dégradation de l’huile. L’indice TOTOX combine ces deux mesures.
Le résultat correspond à la date du test. [2]</li>
<li><strong>Contaminants.</strong> Vérifie les résultats pour les métaux et, séparément,
les PCB et dioxines. Un bon score d’oxydation ne renseigne pas sur le mercure. [2]</li></ul>
<aside>Le filtre IFOS repère une mention sur la fiche du vendeur. Cherche le produit
et le numéro de lot dans le registre du programme [3]. Si le rapport manque,
demande-le au fabricant. Le seuil de concentration de 50 % est un réglage du comparateur.</aside>
<details><summary>Et les oméga-3 du lin ?</summary><p>Le lin apporte surtout de l’ALA.
Le corps peut en transformer une partie en EPA puis en DHA, avec une conversion limitée.
Additionner les milligrammes d’ALA, d’EPA et de DHA masquerait cette différence. [1]</p></details>
"""
SOURCES = [
    ("NIH · Acides gras oméga-3, sources et composition des compléments",
     "https://ods.od.nih.gov/factsheets/Omega3FattyAcids-HealthProfessional/"),
    ("IFOS · Exemple de rapport d’analyse du lot GS21610104 (PDF)",
     "https://certifications.nutrasource.ca/files/IFOS%20Green%20Store%20Ultra%20Clean%20Omega-3%20-%20GS21610104.pdf"),
    ("Nutrasource · Registre des produits certifiés", "https://certifications.nutrasource.ca/certified-products"),
    ("HSN · Huile de poisson 1 000 mg, composition par capsule", "https://www.hsnstore.fr/marques/essential-series/omega-3-huile-de-poisson-1000mg"),
]
