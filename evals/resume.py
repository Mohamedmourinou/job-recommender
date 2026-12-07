"""Does the tailored CV put forward what each offer asks for? The fictional master CV
(samples/cv_maitre_exemple.json) is tailored to 30 real offers of data/jobs.db, and compared with the master
as is (its title, its profile, its first 3 projects, in its order).

    uv run python evals/resume.py                       # LLM answers cached in evals/cache/resume_llm.json
    uv run python evals/resume.py private/cv_maitre.json  # your own master: results in data/, not committed

Measures, all computed without a judge:
- skills in the body: of the skills the offer asks for and the master CV shows, the share that the profile, the
  internships or the projects of the page name (not only the skills list at the bottom);
- relevant projects: of the 3 projects shown, how many show at least one skill the offer asks for;
- title and profile: share accepted by the check at the first draft, after the redrafts, and kept titles.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from jobs.config import get_settings  # noqa: E402
from jobs.llm import LLM  # noqa: E402
from jobs.match import offer_text  # noqa: E402
from jobs.resume import (  # noqa: E402
    PROJECTS_SHOWN,
    base_layout,
    body_skills,
    load_master,
    master_text,
    plain,
    render_html,
    score_items,
    tailor,
)
from jobs.skills import find_skills  # noqa: E402
from jobs.store import Store  # noqa: E402

SAMPLE = ROOT / "samples" / "cv_maitre_exemple.json"
N_OFFERS = 30
MIN_SKILLS = 2  # offers naming fewer skills that the master shows say too little to measure anything


class CachedLLM:
    """Same answers on every run: the evaluation is reproducible and spares the API quota."""

    def __init__(self, llm: LLM, path: Path):
        self.llm, self.path = llm, path
        self.cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.calls = 0
        self.prompts = 0

    def chat_json(self, prompt: str, schema: dict, temperature: float = 0.0) -> dict:
        self.prompts += 1
        key = hashlib.sha1((prompt + json.dumps(schema)).encode()).hexdigest()
        if key not in self.cache:
            self.cache[key] = self.llm.chat_json(prompt, schema, temperature)
            self.calls += 1
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=0), encoding="utf-8")
        return self.cache[key]

    def embed(self, texts, kind):
        return self.llm.embed(texts, kind)


def project_skills(project) -> set[str]:
    return set(find_skills(plain(project.name + "\n" + "\n".join(project.bullets)), implied=True))


def pct(values: list[float]) -> str:
    return f"{100 * sum(values) / len(values):.0f} %"


def main() -> None:
    master_path = Path(sys.argv[1]) if len(sys.argv) > 1 else SAMPLE
    private = master_path.resolve() != SAMPLE.resolve()
    out_dir = get_settings().db_path.parent if private else ROOT / "evals" / "results"
    cache = out_dir / "resume_llm.json" if private else ROOT / "evals" / "cache" / "resume_llm.json"

    cv = load_master(master_path)
    provable = set(find_skills(master_text(cv), implied=True))
    store = Store(get_settings().db_path)
    offers = []
    for offer, _ in store.offers():
        asked = set(find_skills(offer_text(offer))) & provable
        if offer.kind in ("stage", "a_verifier") and len(asked) >= MIN_SKILLS:
            offers.append((hashlib.sha1(offer.id.encode()).hexdigest(), offer, asked))
    offers = [(o, a) for _, o, a in sorted(offers, key=lambda x: x[0])[:N_OFFERS]]
    llm = CachedLLM(LLM(), cache)

    rows, base_cov, tail_cov, base_proj, emb_proj, llm_proj = [], [], [], [], [], []
    first_ok, final_ok, title_kept, drafts = [], [], [], []
    base_body = body_skills(render_html(cv, base_layout(cv), "base"))
    for offer, asked in offers:
        before = llm.prompts
        t = tailor(cv, offer, llm, store)
        n_drafts = llm.prompts - before
        body = body_skills(t.html)
        base_cov.append(len(asked & base_body) / len(asked))
        tail_cov.append(len(asked & body) / len(asked))

        def relevant(indexes: list[int], asked: set[str] = asked) -> int:
            return sum(bool(project_skills(cv.projects[i]) & asked) for i in indexes)

        scores = score_items(cv, offer, llm, store)
        by_embeddings = sorted(range(len(cv.projects)), key=lambda i: -scores.projects[i])[:PROJECTS_SHOWN]
        shown = [i for i, p in enumerate(cv.projects) if any(x["name"] == p.name and x["shown"] for x in t.projects)]
        base_proj.append(relevant(list(range(PROJECTS_SHOWN))))
        emb_proj.append(relevant(by_embeddings))
        llm_proj.append(relevant(shown))
        drafts.append(n_drafts)
        first_ok.append(t.header.adapted and n_drafts == 1)
        final_ok.append(t.header.adapted)
        title_kept.append(t.header.title != cv.title)
        rows.append(
            f"| {offer.title[:60]} | {', '.join(sorted(asked))} | {base_cov[-1]:.0%} → {tail_cov[-1]:.0%} "
            f"| {relevant(shown)}/3 | {'oui' if t.header.adapted else 'non'} ({n_drafts}) | {t.header.title} |"
        )
        print(rows[-1])

    n = len(offers)
    report = [
        "# CV adapté à l'offre",
        "",
        f"CV maître : `{master_path.name}`. {n} offres réelles, stages ou « à vérifier » (Adzuna, base locale),"
        f" qui demandent au moins {MIN_SKILLS} compétences que le CV maître montre."
        " Aucune note de juge : tout est compté.",
        "",
        "| | CV de base | CV adapté |",
        "|---|---|---|",
        f"| Compétences demandées et prouvables, citées dans le corps du CV | {pct(base_cov)} | {pct(tail_cov)} |",
        f"| Projets affichés qui montrent une compétence demandée (sur 3) | {sum(base_proj) / n:.2f} "
        f"| {sum(llm_proj) / n:.2f} |",
        "",
        f"Choix des projets par les seuls embeddings : {sum(emb_proj) / n:.2f} projet(s) pertinent(s) sur 3.",
        "",
        "Titre et profil rédigés par le LLM :",
        f"- acceptés par le contrôle dès le premier jet : {pct(first_ok)} ;",
        f"- acceptés après au plus 3 jets : {pct(final_ok)} ({sum(drafts) / n:.1f} jets en moyenne) ;",
        f"- titre adapté conservé (y compris quand le profil est refusé) : {pct(title_kept)}.",
        "",
        "| Offre | Compétences demandées et prouvables | Dans le corps (base → adapté) | Projets pertinents "
        "| Profil accepté (jets) | Titre |",
        "|---|---|---|---|---|---|",
        *rows,
        "",
    ]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "resume.md").write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report[:16]))
    print(f"\nAppels LLM réels : {llm.calls}")


if __name__ == "__main__":
    main()
