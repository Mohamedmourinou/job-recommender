# Évaluation du classement des offres

2026-12-07 · 314 offres Adzuna (stages et à vérifier) · 3 CV fictifs ([samples/](../../samples)) · juge : `command-a-03-2025`, notes de 0 à 3

| Classement | NDCG@10 | Offres pertinentes dans le top 10 | cv_exemple | cv_data_engineer | cv_data_analyst |
|---|---|---|---|---|---|
| Au hasard | 0.41 | 57% | 0.65 | 0.32 | 0.26 |
| Plus récentes d'abord (ordre Adzuna) | 0.48 | 57% | 0.72 | 0.34 | 0.37 |
| Compétences seules | 0.74 | 93% | 0.84 | 0.74 | 0.64 |
| Similarité sémantique seule | 0.76 | 90% | 0.63 | 0.79 | 0.86 |
| Sémantique 50% + compétences 50% | 0.82 | 93% | 0.70 | 0.88 | 0.88 |
| Sémantique 70% + compétences 30% | 0.84 | 97% | 0.72 | 0.93 | 0.87 |
| Sémantique 85% + compétences 15% | 0.78 | 90% | 0.68 | 0.79 | 0.86 |

Colonnes par CV : NDCG@10. « Pertinente » : note 2 ou 3. Appels LLM : 24.
