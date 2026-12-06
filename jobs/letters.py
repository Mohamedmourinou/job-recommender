"""Cover letters written by the LLM from the CV and the offer, then checked: the letter may only use
facts from the CV. The person reads, edits and sends it themselves."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from jobs.internship import fold
from jobs.models import Offer

PROMPT = """Tu rédiges une lettre de motivation en français pour une candidature à un stage.

Règles impératives :
- Utilise UNIQUEMENT les faits du CV ci-dessous (formation, expériences, projets, outils, résultats chiffrés).
  N'invente aucune expérience, aucun outil, aucun chiffre, aucune qualité qui ne soit pas étayée par le CV.
- Relie 2 ou 3 éléments précis du CV à ce que demande l'offre. Pas de généralités creuses
  (« passionné(e) depuis toujours », « rigoureux et dynamique ») sans fait à l'appui.
- Les missions de l'offre ne sont PAS des expériences du/de la candidat(e) : ne les présente jamais comme
  déjà faites. Si l'offre demande quelque chose que le CV ne montre pas, ne prétends pas le maîtriser :
  tu peux dire l'envie de l'apprendre, en une phrase au plus.
- 230 à 330 mots, 3 ou 4 paragraphes, vouvoiement, ton direct et sobre.
- Commence par « Madame, Monsieur, » et termine par une formule de politesse courte. Pas d'en-tête
  (ni adresse, ni date, ni objet), pas de signature : la personne les ajoute.
{notes}
Rends un JSON :
- letter : la lettre ;
- claims : TOUS les faits sur le/la candidat(e) affirmés dans la lettre (formation, expériences, projets,
  outils, compétences, résultats), chacun avec evidence = l'extrait EXACT du CV (copié mot pour mot,
  quelques mots suffisent) qui le prouve. Un fait sans extrait du CV ne doit pas figurer dans la lettre.
{feedback}

OFFRE : {title} chez {company}
<<<
{offer}
>>>

CV :
<<<
{cv}
>>>"""

SCHEMA = {
    "type": "object",
    "properties": {
        "letter": {"type": "string"},
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"claim": {"type": "string"}, "evidence": {"type": "string"}},
                "required": ["claim", "evidence"],
            },
        },
    },
    "required": ["letter", "claims"],
}


@dataclass
class Check:
    words: int
    unsupported_claims: list[str] = field(default_factory=list)  # evidence not found in the CV
    unknown_numbers: list[str] = field(default_factory=list)  # numbers neither in the CV nor in the offer
    placeholders: list[str] = field(default_factory=list)  # "[Nom de l'entreprise]"
    mentions_company: bool = True

    @property
    def ok(self) -> bool:
        return not (self.unsupported_claims or self.unknown_numbers or self.placeholders) and 180 <= self.words <= 380


@dataclass
class Letter:
    text: str
    claims: list[dict]
    check: Check


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9%]+", " ", fold(text)).strip()


def _numbers(text: str) -> set[str]:
    return {n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", text)}


def check_letter(text: str, claims: list[dict], cv: str, offer: Offer) -> Check:
    cv_norm = _norm(cv)
    unsupported = [c["claim"] for c in claims if _norm(c.get("evidence", "")) not in cv_norm or not c.get("evidence")]
    known = _numbers(cv) | _numbers(offer.title + " " + offer.description)
    unknown = sorted(_numbers(text) - known)
    company = offer.company and _norm(offer.company).split()[0] in _norm(text)
    return Check(
        words=len(text.split()),
        unsupported_claims=unsupported,
        unknown_numbers=unknown,
        placeholders=re.findall(r"\[[^\]]{2,60}\]|\bXXX+\b", text),
        mentions_company=bool(company) if offer.company else True,
    )


SELECT = """Une personne postule à l'offre ci-dessous. Choisis dans son CV les 3 à 5 faits les plus utiles
pour cette offre (formation, expérience, projet, outil, résultat).

Pour chaque fait :
- fact : le fait, reformulé brièvement SANS rien ajouter (pas de compétence, de qualité ni de résultat que le
  CV ne dit pas) ;
- evidence : l'extrait EXACT du CV qui le contient, copié mot pour mot ;
- link : ce que l'offre demande et à quoi ce fait répond (d'après le texte de l'offre).

OFFRE : {title} chez {company}
<<<
{offer}
>>>

CV :
<<<
{cv}
>>>

Rends un JSON : facts = liste de {{fact, evidence, link}}."""

SELECT_SCHEMA = {
    "type": "object",
    "properties": {
        "facts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {k: {"type": "string"} for k in ("fact", "evidence", "link")},
                "required": ["fact", "evidence", "link"],
            },
        }
    },
    "required": ["facts"],
}

WRITE = """Tu rédiges une lettre de motivation en français pour une candidature à un stage.

Sur le/la candidat(e), tu ne peux affirmer QUE les faits listés ci-dessous, sans les enrichir : aucune autre
compétence, expérience, qualité ou capacité (« ma capacité à… », « m'a appris à… », « je maîtrise… ») qui
ne soit pas l'un de ces faits. Le reste de la lettre parle de l'offre et de l'entreprise (d'après l'annonce
uniquement) et de la motivation (« je souhaite », « j'aimerais apprendre »).
- 220 à 320 mots, 3 ou 4 paragraphes, vouvoiement, ton direct et sobre, sans formules creuses.
- Commence par « Madame, Monsieur, » et termine par une formule de politesse courte. Pas d'en-tête ni de
  signature.
{notes}{feedback}
FAITS (avec ce que l'offre demande) :
{facts}

OFFRE : {title} chez {company}
<<<
{offer}
>>>

Rends un JSON : letter = la lettre ; claims = la liste des faits ci-dessus utilisés dans la lettre, avec leur
evidence recopiée telle quelle."""


def feedback(check: Check) -> str:
    problems = [f"- « {c} » n'est pas prouvé par le CV : retire-le." for c in check.unsupported_claims]
    problems += [
        f"- le nombre {n} n'apparaît ni dans le CV ni dans l'offre : retire-le." for n in check.unknown_numbers
    ]
    problems += [f"- espace réservé à remplacer : {p}" for p in check.placeholders]
    if not 180 <= check.words <= 380:
        problems.append(f"- la lettre fait {check.words} mots : vise 230 à 330.")
    return "\nUne première version avait ces problèmes, corrige-les :\n" + "\n".join(problems) + "\n"


def write_letter(
    offer: Offer, cv: str, llm, notes: str = "", attempts: int = 2, method: str = "deux_temps", temperature: float = 0.0
) -> Letter:
    """From the full CV text, the source of truth for the facts. A letter that fails the check is
    rewritten once with the problems listed.

    method "deux_temps": pick facts from the CV (each checked against the CV), then write with those only;
    "direct": one prompt that writes the letter and lists the facts it used.
    temperature > 0 gives another wording (the first draft is deterministic)."""
    if method == "deux_temps":
        return _two_steps(offer, cv, llm, notes, attempts, temperature)
    extra = f"\nCe que la personne veut mettre en avant (à respecter) : {notes.strip()}\n" if notes.strip() else ""
    letter, hint = None, ""
    for _ in range(attempts):
        prompt = PROMPT.format(
            notes=extra,
            feedback=hint,
            title=offer.title,
            company=offer.company or "l'entreprise",
            offer=offer.description,
            cv=cv,
        )
        data = llm.chat_json(prompt, SCHEMA)
        text = data["letter"].strip()
        letter = Letter(text, data["claims"], check_letter(text, data["claims"], cv, offer))
        if letter.check.ok:
            break
        hint = feedback(letter.check)
    return letter


def _two_steps(offer: Offer, cv: str, llm, notes: str, attempts: int, temperature: float) -> Letter:
    context = {"title": offer.title, "company": offer.company or "l'entreprise", "offer": offer.description}
    picked = llm.chat_json(SELECT.format(cv=cv, **context), SELECT_SCHEMA)["facts"]
    cv_norm = _norm(cv)
    facts = [f for f in picked if f["evidence"] and _norm(f["evidence"]) in cv_norm]  # only what the CV says
    listing = "\n".join(f"- {f['fact']} (CV : « {f['evidence']} ») → {f['link']}" for f in facts)
    extra = f"\nÀ mettre en avant, si les faits le permettent : {notes.strip()}\n" if notes.strip() else ""
    letter, hint = None, ""
    for _ in range(attempts):
        prompt = WRITE.format(notes=extra, feedback=hint, facts=listing, **context)
        data = llm.chat_json(prompt, SCHEMA, temperature) if temperature else llm.chat_json(prompt, SCHEMA)
        text = data["letter"].strip()
        # Checked on what the model says it used; shown with the verified facts it was given.
        shown = [{"claim": f["fact"], "evidence": f["evidence"]} for f in facts]
        letter = Letter(text, shown, check_letter(text, data["claims"], cv, offer))
        if letter.check.ok:
            break
        hint = feedback(letter.check)
    return letter
