# Assistant de candidatures : stages data et IA

[![CI](https://github.com/Mohamedmourinou/job-recommender/actions/workflows/ci.yml/badge.svg)](https://github.com/Mohamedmourinou/job-recommender/actions/workflows/ci.yml)

Chercher un stage prend du temps : parcourir des centaines d'annonces, repérer celles qui correspondent à son profil,
écrire une lettre pour chacune, se souvenir de qui relancer. Cet assistant s'occupe de la partie répétitive :

- **Il récupère chaque jour** les offres de stage data et IA publiées en France, via l'API Adzuna. On peut aussi
  coller une offre trouvée ailleurs (Welcome to the Jungle, JobTeaser, LinkedIn…).
- **Il les classe selon le CV**, en indiquant les compétences demandées que le CV montre et celles qui manquent.
- **Il adapte le CV à chaque offre** : à partir d'un « CV maître » qui contient toutes les expériences et tous
  les projets, il choisit les 3 projets les plus utiles, met en avant les puces et les compétences demandées,
  adapte le titre et le profil, et produit un PDF d'une page.
- **Il rédige un brouillon de lettre de motivation** qui n'utilise que des faits du CV, puis le vérifie.
- **Il suit les candidatures** : statut, date d'envoi, date de relance, notes. Une alerte quotidienne liste les
  nouvelles offres pertinentes et les relances à faire.

**C'est la personne qui postule** : l'assistant ne remplit aucun formulaire et n'envoie rien à sa place.

![Offres classées selon le CV](docs/offres.png)

## Comment ça marche

```
Adzuna (8 recherches « stage data… », 30 derniers jours)      offre collée à la main
        │                                                          │
        ▼                                                          ▼
 doublons retirés → stage / alternance / emploi / à vérifier → SQLite ← CV (PDF, DOCX, TXT)
        │                                                          │
        ▼                                                          ▼
 embeddings Cohere des offres                         profil extrait par le LLM + embedding
        └───────────────► score = 70 % similarité sémantique + 30 % compétences ◄─┘
```

- **Stage ou non ?** Ni Adzuna ni France Travail n'ont de filtre « stage ». Le titre, puis la description, sont
  analysés : stage, alternance ou emploi, en écartant les faux positifs (« maître de stage », « stages de football »).
  Adzuna coupe les descriptions à 500 caractères. Quand ce début ne dit rien, l'offre est classée « à vérifier »
  plutôt qu'exclue : sur les vraies offres, ce sont souvent des sujets de stage (« Étude des applications de l'IA… »).
- **Score** : similarité entre l'embedding du profil et celui de l'offre (Cohere `embed-v4.0`), complétée par la
  part des compétences demandées que le CV montre. Ces compétences viennent d'un vocabulaire de 53 compétences data et
  IA, avec leurs variantes d'écriture. Un CV qui cite scikit-learn montre aussi le machine learning. Une offre qui ne
  nomme qu'une ou deux compétences pèse peu (lissage), car son texte est souvent coupé.
- **Lettre en deux temps** :
  1. Le LLM choisit dans le CV les 3 à 5 faits utiles pour l'offre, chacun avec l'extrait exact du CV. Les extraits
     introuvables dans le CV sont écartés.
  2. Il rédige la lettre avec ces faits seulement.

  La lettre est ensuite contrôlée : chiffres absents du CV et de l'offre, espaces réservés (« [Entreprise] »),
  longueur. En cas d'échec, une réécriture est demandée avec la liste des problèmes.

![Lettre et vérification](docs/lettre.png)

- **CV adapté à l'offre.** Le CV maître est un fichier JSON (exemple : [samples/cv_maitre_exemple.json](samples/cv_maitre_exemple.json))
  avec la formation, les stages, tous les projets et les compétences. Pour une offre :
  1. le LLM choisit les 3 projets les plus utiles. Pour l'aider, chaque projet indique les compétences demandées
     par l'offre qu'il montre. Si sa réponse n'est pas valide, les projets sont classés par similarité
     d'embeddings ;
  2. dans chaque stage, les puces sont triées par proximité avec l'offre, et les compétences demandées passent en
     tête de leur ligne. **Les puces ne sont jamais réécrites**, seulement choisies et ordonnées ;
  3. le LLM rédige le titre et le profil. La première phrase du profil (la formation) est imposée ;
  4. le titre et le profil sont contrôlés, avec jusqu'à 3 essais, puis le profil du CV maître est gardé. Le
     contrôle refuse :
     - une compétence ou un chiffre absent du CV maître ;
     - un mot repris de l'offre que le CV n'emploie jamais (« IA frugale ») ;
     - une compétence attribuée aux stages alors que seuls les projets la montrent ;
  5. le CV est mis en page avec WeasyPrint. Tant qu'il dépasse une page, la puce la moins utile est retirée.

## Résultats

### Classement des offres

Le test porte sur 314 offres réelles (Adzuna, récupérées le 7 décembre 2026) et 3 CV fictifs aux profils différents : IA et LLM,
data engineering, data analyse et BI ([samples/](samples)). Un juge LLM note de 0 à 3 la pertinence de chaque offre
pour chaque CV. Seules les offres classées dans le top 15 par une méthode au moins, plus 15 offres tirées au hasard,
sont jugées (méthode de « pooling » de TREC). Détail : [evals/results/ranking.md](evals/results/ranking.md).

| Classement | NDCG@10 | Offres pertinentes dans le top 10 |
|---|---|---|
| Au hasard | 0,41 | 57 % |
| Plus récentes d'abord (ordre d'Adzuna) | 0,48 | 57 % |
| Compétences seules | 0,74 | 93 % |
| Similarité sémantique seule | 0,76 | 90 % |
| **Sémantique 70 % + compétences 30 % (retenu)** | **0,84** | **97 %** |

Les deux signaux se complètent : 50/50 donne 0,82 et 85/15 donne 0,78. Le poids de 70/30 avait été fixé avant ce
test. Le profil IA reste le moins bien servi (0,72) : son stage de data analyst rapproche son embedding des offres
d'analyse de données.

### Fidélité des lettres

8 lettres pour les offres les mieux classées du CV IA. Un juge LLM relève chaque affirmation sur la candidate, cite
l'extrait du CV qui la justifie et indique ce que la phrase ajoute. Un fait n'est « étayé » que si l'extrait existe
vraiment dans le CV et que la phrase n'ajoute rien.

Le juge a d'abord été vérifié : dans une lettre où 3 faits inventés ont été insérés, il les retrouve tous les 3. Un
premier juge, plus global, validait presque tout ; il a été remplacé. Détail :
[evals/results/letters.md](evals/results/letters.md).

| Rédaction | Contrôle automatique réussi | Faits non étayés par lettre |
|---|---|---|
| Directe (un seul prompt) | 75 % | 3,5 |
| Directe + contrôle et réécriture | 75 % | 3,5 |
| **En deux temps : faits vérifiés, puis rédaction (retenu)** | **100 %** | **1,6** |

La réécriture seule ne change rien : le contrôle automatique ne voit que les faits que le LLM déclare. Choisir les
faits avant d'écrire divise les inventions par deux. Il reste en moyenne 1,6 fait non étayé par lettre, surtout des
généralisations (« des compétences solides en analyse de données »). Une lettre reste donc **un brouillon à relire** ;
l'interface affiche les faits utilisés et les points à vérifier.

### CV adapté à l'offre

Le CV maître fictif est adapté à 11 offres réelles qui demandent au moins 2 compétences qu'il montre. Il est
comparé au même CV maître pris tel quel : son titre, son profil et ses 3 premiers projets. Tout est compté, sans
juge. Détail : [evals/results/resume.md](evals/results/resume.md).

| | CV de base | CV adapté |
|---|---|---|
| Compétences demandées (et que le CV maître montre) citées dans le profil, les stages ou les projets | 89 % | **100 %** |
| Projets affichés qui montrent une compétence demandée (sur 3) | 1,36 | **2,18** |

- **Choix des projets.** Avec les seuls embeddings, on obtient 2,09 projets pertinents sur 3. Sur les annonces
  coupées par Adzuna, les embeddings se trompent nettement : pour une offre « Data Engineer » sans compétence
  nommée, le projet de streaming Kafka/Spark arrivait dernier. D'où le choix par le LLM.
- **Contrôle du titre et du profil.** Les premiers essais ont fait apparaître deux inventions :
  - « Stages en IA frugale » : le sujet de l'offre, attribué au candidat ;
  - un projet personnel présenté comme un stage.

  Les règles du contrôle viennent de là. Un contrôle trop large refusait aussi des mots légitimes (« étudiante »,
  « générative »), et le LLM mettait trop de passages en gras. Une fois ces faux refus corrigés, les 11 profils
  passent au premier essai.

![Suivi des candidatures](docs/suivi.png)

## Lancer le projet

Prérequis : Docker, et pour le développement [uv](https://docs.astral.sh/uv/) et Node 22.

1. Créer une clé [Cohere](https://dashboard.cohere.com) (gratuite, 1 000 appels par mois) et une clé
   [Adzuna](https://developer.adzuna.com/signup).
2. Lancer :

```bash
cp .env.example .env                 # puis renseigner les clés
docker compose up -d --build         # interface : http://localhost:3003, API : http://localhost:8003/docs
```

3. Pour le CV adapté, copier `samples/cv_maitre_exemple.json` en `private/cv_maitre.json` et le remplir avec
   toutes ses expériences et tous ses projets. Dans les puces, `<b>…</b>` met un chiffre en gras.
4. Dans l'interface :
   1. **Mon CV** : importer son CV.
   2. **Offres** : cliquer sur « Chercher de nouvelles offres ».
   3. Sur une offre : « Adapter mon CV », puis « Rédiger la lettre ».

**Alerte quotidienne.** Elle cherche les nouvelles offres, puis écrit `data/alertes/<date>.html`. Elle l'envoie aussi
par e-mail si `SMTP_*` et `ALERT_TO` sont renseignés. Pour la lancer chaque matin, ajouter cette ligne au cron :

```
0 8 * * * cd /chemin/vers/job-recommender && docker compose run --rm alert
```

**Développement :**

```bash
uv sync
uv run pytest                        # 64 tests, sans réseau : faux LLM et fausse API Adzuna
uv run uvicorn jobs.api:app --port 8003 --reload
cd web && npm ci && npm run dev      # http://localhost:5173
uv run python evals/ranking.py       # évaluations (réponses du LLM en cache dans evals/cache/)
uv run python evals/letters.py
uv run python evals/resume.py
```

**Consommation d'API.** Une recherche coûte environ 11 appels Adzuna, plus 1 appel Cohere par lot de 96 nouvelles
offres. Un CV importé coûte 2 appels, un CV adapté 1 à 3 (plus 1 la première fois, pour les embeddings du CV
maître), une lettre 2 à 3.

## Organisation

```
jobs/
  sources/adzuna.py  client Adzuna, doublons
  internship.py      stage, alternance, emploi ou à vérifier
  skills.py          vocabulaire des compétences et déductions (scikit-learn → machine learning)
  cv.py              lecture du CV, profil extrait par le LLM
  match.py           score et explication (compétences présentes et manquantes)
  resume.py          CV adapté à l'offre : choix, ordre, titre et profil contrôlés, PDF d'une page
  letters.py         lettre en deux temps et contrôle
  store.py           SQLite : offres, profil, candidatures, historique
  pipeline.py        recherche → base → embeddings → classement
  alert.py           alerte quotidienne (HTML, e-mail facultatif)
  api.py             FastAPI
web/                 React + Vite : offres, fiche et lettre, candidatures, CV, ajout d'une offre
evals/               évaluation du classement, des lettres et des CV adaptés
samples/             CV fictifs et CV maître fictif (démo, tests et évaluations)
```

## Données et vie privée

- **Le CV reste local.** Il est stocké dans `data/jobs.db`, qui est ignoré par Git, comme `private/` (CV maître)
  et `data/cv/` (CV adaptés). Son texte est envoyé à Cohere pour extraire le profil, adapter le CV et rédiger
  les lettres.
- **Les offres Adzuna ne sont pas publiées dans ce dépôt.** Elles sont stockées localement, et chaque offre renvoie
  vers Adzuna (lien `redirect_url`), conformément à leurs conditions.
- **France Travail.** Son API « Offres d'emploi » n'est plus ouverte aux nouveaux utilisateurs (voir sa
  fiche sur data.gouv.fr) : elle n'est donc pas branchée.

## Limites

- **Descriptions incomplètes** : Adzuna ne fournit que les 500 premiers caractères. Le classement s'appuie surtout
  sur le titre et le début de l'annonce. Coller le texte complet (bouton prévu) améliore l'analyse et la lettre.
- **Évaluations jugées par un LLM**, de la même famille que celui qui classe et rédige. Les notes ont été contrôlées
  (faits inventés retrouvés), mais une annotation humaine plus large serait plus solide. 3 CV et 8 lettres restent
  un petit échantillon.
- **Offres qui changent tous les jours** : les évaluations portent sur les offres du 7 décembre 2026 et ne sont pas
  rejouables à l'identique sur d'autres offres.
- **CV adapté : un contrôle par le vocabulaire.** Il repère une compétence, un chiffre ou un mot de l'offre absent
  du CV, mais pas une exagération formulée avec les mots du CV (« en production » pour un déploiement local).
  Le titre et le profil restent à relire. Les 11 offres de l'évaluation sont un petit échantillon.
- **Le score ne connaît ni le lieu, ni la durée, ni la date de début** : ils sont affichés, à vous de trier.
