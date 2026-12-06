"""Neither Adzuna nor France Travail has an internship filter: tell internships apart from the text."""

from __future__ import annotations

import re
import unicodedata

from jobs.models import Kind


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


INTERNSHIP = re.compile(
    r"\bstages?\b|\bstagiaires?\b|\binternships?\b|\bintern\b|convention de stage|fin d'etudes|\bpfe\b"
)
WORK_STUDY = re.compile(r"\balternance\b|\balternant|\bapprenti|\bapprentissage\b|professionnalisation|work[- ]study")
# "stage" that is not an internship offered to the candidate.
NOT_INTERNSHIP = re.compile(
    r"(maitre|tuteur|tutrice|responsable|gestionnaire|animateur|animatrice|encadr\w*|charge\w*|coordinat\w*)"
    r" (de |des |d'|les |un |une )?(stages?|stagiaires?)"
    r"|stages? (de|en) (football|tennis|natation|surf|equitation|vacances|recuperation de points)"
    r"|early stage|late stage|stage (gate|manager)|on stage|backstage"
)
JOB = re.compile(r"\bcdi\b|\bcdd\b|freelance|\bsenior\b|\bconfirme|experimente|\blead\b|\d+\s*ans d'experience")


def classify(title: str, description: str, truncated: bool = False) -> Kind:
    """The title decides when it is explicit, then the description. When neither says anything and
    the description is cut (Adzuna), the offer may still be an internship: it is left to check."""
    t, d = (NOT_INTERNSHIP.sub(" ", fold(x)) for x in (title, description))
    for text in (t, d):
        if INTERNSHIP.search(text):
            return "stage"  # "Stage / Alternance" too: open to an intern
        if WORK_STUDY.search(text):
            return "alternance"
        if JOB.search(text):
            return "emploi"
    return "a_verifier" if truncated else "emploi"
