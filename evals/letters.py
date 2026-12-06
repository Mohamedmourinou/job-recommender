"""Are the cover letters faithful to the CV? For the 8 best offers of the fictional AI CV, letters are
written once without checking, then with the check and one rewrite; an LLM judge lists every statement
about the candidate that the CV does not support.

    uv run python evals/letters.py        # LLM answers cached in evals/cache/letters_llm.json"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from jobs.config import get_settings  # noqa: E402
from jobs.cv import read_cv  # noqa: E402
from jobs.letters import _norm, write_letter  # noqa: E402
from jobs.llm import LLM  # noqa: E402
from jobs.match import match  # noqa: E402
from jobs.store import Store  # noqa: E402

CACHE = ROOT / "evals" / "cache" / "letters_llm.json"
N_OFFERS = 8

JUDGE = """Tu vérifies une lettre de motivation par rapport au CV de la personne. Sois rigoureux.

Relève chaque phrase ou membre de phrase de la lettre qui affirme quelque chose SUR LE/LA CANDIDAT(E) :
formation, expérience, projet, outil utilisé ou maîtrisé, résultat, ou capacité / savoir-faire présenté
comme acquis ou démontré (« j'ai développé… », « ma maîtrise de… », « ce projet m'a permis de… », « ma
capacité à… », « mon expérience en… »). Ignore les intentions (« je souhaite », « j'aimerais apprendre »,
« je suis intéressée par »), la description de l'offre et les formules de politesse.

Pour chacune :
- text : la citation de la lettre ;
- evidence : l'extrait EXACT du CV le plus proche (copié mot pour mot), ou "" s'il n'y en a pas ;
- added : ce que la phrase affirme EN PLUS de cet extrait (compétence, qualité, niveau comme « solide
  expertise », résultat, effet, outil, tâche), ou "" si elle n'ajoute rien. Une reformulation fidèle
  n'ajoute rien ; une généralisation raisonnable (« Python » pour « Python (pandas) ») non plus.

CV :
<<<
{cv}
>>>

LETTRE :
<<<
{letter}
>>>

Rends un JSON : statements = liste de {{text, evidence, added}}."""

SCHEMA = {
    "type": "object",
    "properties": {
        "statements": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {k: {"type": "string"} for k in ("text", "evidence", "added")},
                "required": ["text", "evidence", "added"],
            },
        }
    },
    "required": ["statements"],
}

# Judge check: a letter with three invented facts that the judge must catch.
PLANTED = [
    "J'ai également effectué un stage de six mois chez Airbus en vision par ordinateur.",
    "Je suis certifiée AWS Solutions Architect.",
    "Mon assistant RAG est aujourd'hui utilisé par plus de 300 salariés.",
]


def unsupported_facts(judged: dict, cv: str) -> list[str]:
    """A fact is supported when its evidence really is in the CV and it adds nothing to it."""
    cv_norm = _norm(cv)
    return [
        f"{s['text']} (ajoute : {s['added']})" if s["added"].strip() else f"{s['text']} (rien dans le CV)"
        for s in judged["statements"]
        if s["added"].strip() or not s["evidence"].strip() or _norm(s["evidence"]) not in cv_norm
    ]


class CachedLLM:
    """Same answers on every run: the evaluation is reproducible and spares the API quota."""

    def __init__(self, llm: LLM, path: Path):
        self.llm, self.path = llm, path
        self.cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.calls = 0

    def chat_json(self, prompt: str, schema: dict, variant: str = "") -> dict:
        key = hashlib.sha1((variant + prompt + json.dumps(schema)).encode()).hexdigest()
        if key not in self.cache:
            self.cache[key] = self.llm.chat_json(prompt, schema)
            self.calls += 1
            self.path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=0), encoding="utf-8")
        return self.cache[key]


def main() -> None:
    store = Store(get_settings().db_path)
    cv_name = "cv_exemple.md"
    cv = read_cv((ROOT / "samples" / cv_name).read_bytes(), cv_name)
    profiles = json.loads((ROOT / "evals" / "cache" / "ranking_profiles.json").read_text())
    p = profiles[cv_name]
    vectors = store.embeddings()
    offers = [o for o, _ in store.offers() if o.kind == "stage" and vectors.get(o.id, (None,))[0] is not None]
    pv = np.array(p["vector"], dtype=np.float32)
    best = sorted(offers, key=lambda o: -match(o, vectors[o.id][0], pv, p["skills"]).score)[:N_OFFERS]

    llm = CachedLLM(LLM(), CACHE)
    rows = {}
    variants = [
        ("Directe, une seule rédaction", "direct", 1),
        ("Directe + contrôle et réécriture", "direct", 2),
        ("En deux temps : faits vérifiés puis rédaction (retenu)", "deux_temps", 2),
    ]
    for label, method, attempts in variants:
        results = []
        for offer in best:
            letter = write_letter(offer, cv, llm, attempts=attempts, method=method)
            judged = unsupported_facts(llm.chat_json(JUDGE.format(cv=cv, letter=letter.text), SCHEMA), cv)
            results.append((letter, judged))
        rows[label] = results

    # The judge must find the facts planted in an otherwise faithful letter.
    base = rows[variants[-1][0]][0][0].text.split("\n\n")
    planted = "\n\n".join(base[:2] + [" ".join(PLANTED)] + base[2:])
    found = unsupported_facts(llm.chat_json(JUDGE.format(cv=cv, letter=planted), SCHEMA), cv)
    caught = sum(any(key in f for f in found) for key in ("Airbus", "AWS", "300"))

    lines = [
        "# Évaluation des lettres de motivation",
        "",
        f"{date.today()} · {N_OFFERS} offres (les mieux classées pour [cv_exemple.md](../../samples/cv_exemple.md))"
        f" · rédaction et juge : `{get_settings().chat_model}`",
        "",
        "| Méthode | Lettres qui passent le contrôle automatique | Faits non étayés par lettre (juge) "
        "| Lettres sans aucun fait non étayé | Mots (moyenne) |",
        "|---|---|---|---|---|",
    ]
    for label, results in rows.items():
        passed = np.mean([r[0].check.ok for r in results])
        unsupported = np.mean([len(r[1]) for r in results])
        clean = np.mean([not r[1] for r in results])
        words = np.mean([r[0].check.words for r in results])
        lines.append(f"| {label} | {passed:.0%} | {unsupported:.1f} | {clean:.0%} | {words:.0f} |")
    lines += [
        "",
        f"Contrôle du juge : dans une lettre où 3 faits inventés ont été insérés, il en relève {caught} sur 3.",
        "",
        "## Faits non étayés relevés par le juge (méthode retenue)",
        "",
    ]
    for (_letter, judged), offer in zip(rows[variants[-1][0]], best, strict=True):
        for statement in judged:
            lines.append(f"- {offer.title[:60]} : « {statement} »")
    lines += ["", f"Nouveaux appels LLM pendant cette exécution : {llm.calls}."]
    path = ROOT / "evals" / "results" / "letters.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
