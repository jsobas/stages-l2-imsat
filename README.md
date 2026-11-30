# Stages L2 IMSAT – site mis à jour automatiquement

Ce dossier contient tout ce qu'il faut pour publier la page des offres de stage sur **GitHub Pages**. Les offres y sont mises à jour **chaque lundi matin par un programme Python**, sans Claude et sans frais.

```
collect.py                          programme qui lit les sites carrières et filtre les offres
manual.json                         vos corrections à la main (offres à ajouter ou à exclure)
requirements.txt                    bibliothèques Python nécessaires
site/index.html                     la page (style université de Bordeaux)
site/offres.json                    les offres (réécrit chaque lundi)
.github/workflows/mise-a-jour.yml   l'automatisation du lundi
```

---

## Mise en place (une seule fois, environ 15 minutes)

### 1. Créer un compte GitHub
Allez sur <https://github.com/signup> et créez un compte gratuit. Une adresse universitaire convient.

### 2. Créer le dépôt
1. Cliquez sur **New repository** (bouton vert, ou <https://github.com/new>).
2. Nom : `stages-l2-imsat` (le nom apparaîtra dans l'adresse du site).
3. Choisissez **Public**. C'est nécessaire pour GitHub Pages gratuit, et les offres sont de toute façon publiques.
4. Cliquez sur **Create repository**.

### 3. Déposer les fichiers
1. Sur la page du dépôt, cliquez sur **uploading an existing file**.
2. Glissez-déposez `collect.py`, `manual.json`, `requirements.txt`, `README.md` et le dossier `site` entier.
3. Cliquez sur **Commit changes**.

Le dossier `.github` commence par un point : il est souvent masqué par le Finder (Mac) ou l'Explorateur (Windows) et ne passe pas toujours par le glisser-déposer. Créez donc ce fichier à la main :

4. Cliquez sur **Add file → Create new file**.
5. Dans le nom du fichier, tapez exactement : `.github/workflows/mise-a-jour.yml`
6. Copiez-collez tout le contenu du fichier `mise-a-jour.yml` fourni.
7. Cliquez sur **Commit changes**.

### 4. Autoriser l'automatisation à écrire
**Settings → Actions → General**, tout en bas, rubrique *Workflow permissions* : cochez **Read and write permissions**, puis **Save**.

### 5. Activer le site
**Settings → Pages**, rubrique *Build and deployment* : dans *Source*, choisissez **GitHub Actions**.

### 6. Premier lancement
1. Onglet **Actions**, cliquez sur **Mise à jour des offres de stage** dans la colonne de gauche.
2. Cliquez sur **Run workflow**, puis à nouveau sur **Run workflow**.
3. Au bout de 5 à 10 minutes, deux coches vertes apparaissent.

Le site est alors en ligne à l'adresse :
**`https://VOTRE-IDENTIFIANT.github.io/stages-l2-imsat/`**
(elle s'affiche aussi dans **Settings → Pages**). C'est ce lien que vous donnez aux étudiants.

Ensuite, tout est automatique : chaque lundi vers 7 h, le programme relit les sites, met à jour `site/offres.json` et republie la page.

---

## Au quotidien

**Voir ce qui s'est passé un lundi** : onglet **Actions**, cliquez sur la dernière exécution, puis sur l'étape *Collecter les offres*. Pour chaque source, vous y voyez le nombre d'annonces lues et retenues, et les raisons de rejet. Le fichier `site/offres.json` contient aussi ces chiffres (`stats`) et les éventuelles erreurs (`erreurs`).

**Retirer une offre qui ne convient pas** : ouvrez `manual.json`, cliquez sur le crayon ✏️ et ajoutez son lien dans `exclure` :
```json
"exclure": ["https://thales.wd3.myworkdayjobs.com/Careers/job/..."],
```
Puis **Commit changes**. La mise à jour se relance seule et la page est republiée en 5 à 10 minutes.

**Ajouter une offre trouvée ailleurs** (forum, réseau, candidature spontanée acceptée…), dans `ajouter` :
```json
"ajouter": [
  {"titre": "Technicien maintenance avion", "entreprise": "Sabena technics",
   "ville": "Mérignac (33)", "region": "Nouvelle-Aquitaine", "bm": true,
   "duree": "3 mois", "debut": "Mai 2027", "niveau": "Bac+2",
   "specs": ["Structure"], "url": "https://...", "note": "Contact : service RH"}
]
```
Valeurs possibles pour `specs` : `Avionique`, `Structure`, `Structure composite`, `Systèmes embarqués`, `Transverse`.

**Corriger une offre trouvée par le programme** (par exemple sa spécialité), dans `corriger` :
```json
"corriger": [{"url": "https://...", "specs": ["Avionique"], "note": "Très adapté aux L2"}]
```

**Lancer une mise à jour sans attendre lundi** : **Actions → Mise à jour des offres de stage → Run workflow**.

**Mettre en pause l'été** : **Actions → Mise à jour des offres de stage → ⋯ → Disable workflow**. Pour reprendre à l'automne : **Enable workflow**.

---

## Comment le programme choisit les offres

Il lit les sites carrières de **Thales**, **Airbus** (Airbus Atlantic, Airbus Helicopters…), **Dassault Aviation**, **Daher**, **Sabena technics**, **Liebherr-Aerospace**, **Latécoère** et du **CEA**. **Safran** et **ArianeGroup** bloquent les serveurs GitHub : leurs offres sont relues une fois par mois par Claude et inscrites dans `manual.json`. L'**AIA de Bordeaux** ne publie pas d'offres de stage (candidature spontanée). Il garde une annonce si :
- c'est un **stage** (ni alternance, ni CDI/CDD) dans un domaine technique (communication, RH, achats, finance, logistique… sont écartés) ;
- le **niveau** demandé inclut Bac+1 à Bac+3 (BTS, BUT, DUT, licence, 1re année d'école d'ingénieur). Les annonces réservées aux Bac+5 sont écartées ;
- la **durée** indiquée permet de faire 8 semaines à 4 mois. Les annonces sans durée sont écartées ;
- la **période** est compatible avec mai–août. Un début prévu avant mai mais « ajustable » donne une offre marquée « À vérifier ».

La spécialité de L3 est devinée à partir de mots-clés (« électronique », « composite », « CATIA »…) : elle peut être approximative.

**Limites à connaître**
- Des règles automatiques se trompent parfois : quelques offres en trop, ou manquées. `manual.json` sert à corriger.
- Si un site change sa présentation, le programme peut ne plus le lire. Les offres de la semaine précédente sont alors conservées et une erreur s'affiche dans le journal de l'onglet Actions. Il faudra adapter `collect.py` : Claude ou un collègue informaticien peut le faire en quelques minutes à partir du message d'erreur.
- Sur un dépôt public, GitHub peut suspendre les tâches programmées après une longue période sans activité. Si la page n'est plus mise à jour, allez dans **Actions** et cliquez sur **Enable workflow**.
- Le programme interroge les sites une fois par semaine, lentement, comme un visiteur. Il ne contourne aucune protection : les sites protégés par une vérification anti-robot, comme Aerocontact, ne sont pas lus.

---

## Tester sur un ordinateur (facultatif)

```bash
pip install -r requirements.txt
python collect.py            # toutes les sources
python collect.py thales     # une seule source
```
Puis ouvrez `site/index.html` via un petit serveur local (`python -m http.server` dans le dossier `site`), car la page charge `offres.json`.
