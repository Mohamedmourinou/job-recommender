"""Does the score rank the offers that suit a CV first? Three fictional CVs, the real Adzuna offers in
data/jobs.db, and an LLM judge that grades each (CV, offer) pair from 0 to 3.

    uv run python evals/ranking.py

Pooling (as in TREC): only the offers some method ranks in its top 15, plus 15 random ones, are judged;
unjudged offers count as not relevant. Judgements are cached in evals/cache/ranking_judge.json."""

from __future__ import annotations

import json
import random
import sys
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from jobs.config import get_settings  # noqa: E402
from jobs.cv import extract_profile, profile_skills, profile_text, read_cv  # noqa: E402
from jobs.llm import LLM  # noqa: E402
from jobs.match import PRIOR, offer_text, semantic, text_hash  # noqa: E402
from jobs.skills import find_skills  # noqa: E402
from jobs.store import Store  # noqa: E402

CVS = ["cv_exemple.md", "cv_data_engineer.md", "cv_data_analyst.md"]
CACHE = ROOT / "evals" / "cache"
RESULTS = ROOT / "evals" / "results"
POOL_DEPTH, RANDOM_EXTRA, K = 15, 15, 10

JUDGE = """Tu aides un(e) étudiant(e) à trier des offres. Voici son CV, puis des offres (seul le début de
chaque annonce est disponible). Note chaque offre selon qu'elle vaut la peine de postuler POUR CE CV :
3 = très pertinente : le métier et les compétences demandées correspondent au CV et à ce qu'il/elle cherche ;
2 = pertinente : bon domaine, correspondance partielle ;
1 = peu pertinente : domaine voisin ou compétences assez éloignées ;
0 = hors sujet pour ce profil.
Ne tiens pas compte du lieu ni des dates.

CV :
<<<
{cv}
>>>

OFFRES :
{offers}

Rends un JSON : grades = liste de {{id, grade}} pour chaque offre."""

SCHEMA = {
    "type": "object",
    "properties": {
        "grades": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "string"}, "grade": {"type": "integer"}},
                "required": ["id", "grade"],
            },
        }
    },
    "required": ["grades"],
}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def profiles(llm: LLM) -> dict:
    """Profile and embedding of each fictional CV (cached: they never change)."""
    path = CACHE / "ranking_profiles.json"
    cache = load_json(path)
    for name in CVS:
        cv = read_cv((ROOT / "samples" / name).read_bytes(), name)
        if cache.get(name, {}).get("hash") != text_hash(cv):
            profile = extract_profile(cv, llm)
            vector = llm.embed([profile_text(profile)], "search_query")[0]
            cache[name] = {"hash": text_hash(cv), "skills": profile_skills(profile, cv), "vector": vector.tolist()}
    path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return cache


def methods(offers, vectors, profile) -> dict[str, list[str]]:
    """Offer ids, best first, for each way of ranking."""
    pv, skills = np.array(profile["vector"], dtype=np.float32), profile["skills"]
    sem = {o.id: semantic(float(vectors[o.id] @ pv)) for o in offers}
    asked = {o.id: find_skills(offer_text(o)) for o in offers}
    shrunk = {i: (sum(s in skills for s in a) + 0.5 * PRIOR) / (len(a) + PRIOR) for i, a in asked.items()}
    rng = random.Random(0)
    ranked = {
        "Au hasard": rng.sample([o.id for o in offers], len(offers)),
        "Plus récentes d'abord (ordre Adzuna)": [o.id for o in sorted(offers, key=lambda o: o.created, reverse=True)],
        "Compétences seules": sorted(shrunk, key=lambda i: -shrunk[i]),
        "Similarité sémantique seule": sorted(sem, key=lambda i: -sem[i]),
    }
    for w in (0.5, 0.7, 0.85):
        score = {i: w * sem[i] + (1 - w) * shrunk[i] for i in sem}
        ranked[f"Sémantique {w:.0%} + compétences {1 - w:.0%}"] = sorted(score, key=lambda i: -score[i])
    return ranked


def judge(llm: LLM, cv_name: str, cv: str, offers: list, cache: dict) -> dict[str, int]:
    todo = [o for o in offers if f"{cv_name}|{o.id}" not in cache]
    for start in range(0, len(todo), 12):
        batch = todo[start : start + 12]
        listing = "\n\n".join(f"[{o.id}] {o.title} · {o.company or ''}\n{o.description}" for o in batch)
        result = llm.chat_json(JUDGE.format(cv=cv, offers=listing), SCHEMA)
        for g in result["grades"]:
            if any(o.id == g["id"] for o in batch):
                cache[f"{cv_name}|{g['id']}"] = max(0, min(3, int(g["grade"])))
        (CACHE / "ranking_judge.json").write_text(json.dumps(cache, indent=0), encoding="utf-8")
    return {o.id: cache.get(f"{cv_name}|{o.id}", 0) for o in offers}


def ndcg(ranking: list[str], grades: dict[str, int], k: int = K) -> float:
    gains = [2 ** grades.get(i, 0) - 1 for i in ranking[:k]]
    dcg = sum(g / np.log2(r + 2) for r, g in enumerate(gains))
    ideal = sorted((2**g - 1 for g in grades.values()), reverse=True)[:k]
    idcg = sum(g / np.log2(r + 2) for r, g in enumerate(ideal))
    return dcg / idcg if idcg else 0.0


def main() -> None:
    store = Store(get_settings().db_path)
    vectors = {i: v for i, (v, _) in store.embeddings().items() if v is not None}
    offers = [o for o, _ in store.offers() if o.kind in ("stage", "a_verifier") and o.id in vectors]
    if not offers:
        raise SystemExit("Aucune offre en base : lancez d'abord une recherche (POST /api/refresh)")
    llm = LLM()
    profs = profiles(llm)
    cache = load_json(CACHE / "ranking_judge.json")
    by_id = {o.id: o for o in offers}

    table: dict[str, list[tuple[float, float]]] = {}
    for name in CVS:
        ranked = methods(offers, vectors, profs[name])
        pool = {i for r in ranked.values() for i in r[:POOL_DEPTH]}
        pool |= set(random.Random(1).sample(sorted(by_id), RANDOM_EXTRA))
        cv = read_cv((ROOT / "samples" / name).read_bytes(), name)
        grades = judge(llm, name, cv, [by_id[i] for i in sorted(pool)], cache)
        for method, ranking in ranked.items():
            precision = sum(grades.get(i, 0) >= 2 for i in ranking[:K]) / K
            table.setdefault(method, []).append((ndcg(ranking, grades), precision))
        print(f"{name}: {len(pool)} offres jugées, {sum(g >= 2 for g in grades.values())} pertinentes")

    lines = [
        "# Évaluation du classement des offres",
        "",
        f"{date.today()} · {len(offers)} offres Adzuna (stages et à vérifier)"
        " · 3 CV fictifs ([samples/](../../samples))"
        f" · juge : `{get_settings().chat_model}`, notes de 0 à 3",
        "",
        f"| Classement | NDCG@{K} | Offres pertinentes dans le top {K} | "
        + " | ".join(n.removesuffix(".md") for n in CVS)
        + " |",
        "|---|---|---|" + "---|" * len(CVS),
    ]
    for method, scores in table.items():
        n = np.mean([s[0] for s in scores])
        p = np.mean([s[1] for s in scores])
        per_cv = " | ".join(f"{s[0]:.2f}" for s in scores)
        lines.append(f"| {method} | {n:.2f} | {p:.0%} | {per_cv} |")
    lines += ["", f"Colonnes par CV : NDCG@{K}. « Pertinente » : note 2 ou 3. Appels LLM : {llm.calls}."]
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "ranking.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
