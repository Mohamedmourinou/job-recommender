"""The CV: text from PDF / DOCX / TXT / Markdown, then a structured profile extracted by the LLM.

The profile is what the letters are allowed to use: nothing that is not in the CV."""

from __future__ import annotations

import io
from pathlib import Path

from jobs.models import Profile
from jobs.skills import find_skills

SUFFIXES = (".pdf", ".docx", ".txt", ".md")


def read_cv(data: bytes, filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
    elif suffix == ".docx":
        from docx import Document

        doc = Document(io.BytesIO(data))
        cells = [c.text for t in doc.tables for row in t.rows for c in row.cells]
        text = "\n".join([p.text for p in doc.paragraphs] + cells)
    elif suffix in (".txt", ".md"):
        text = data.decode("utf-8", errors="replace")
    else:
        raise ValueError(f"Format non pris en charge : {suffix} (PDF, DOCX, TXT ou MD)")
    text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    if len(text) < 200:
        raise ValueError("Presque aucun texte lu dans ce CV (PDF scanné ?) : essayez la version DOCX ou TXT")
    return text


def find_cv(folder: Path) -> Path | None:
    files = sorted((p for p in folder.glob("*") if p.suffix.lower() in SUFFIXES), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


PROMPT = """Voici le CV d'un(e) étudiant(e) qui cherche un stage. Extrais-en un profil structuré, en français.

Règles :
- N'utilise QUE ce qui est écrit dans le CV. N'invente rien, ne déduis pas de compétence non citée.
- N'inclus aucune donnée personnelle de contact (nom, téléphone, e-mail, adresse, âge).
- summary : 2 phrases factuelles (formation actuelle, domaine visé).
- education : une ligne par diplôme ou formation, avec école et années.
- experiences : stages, emplois, alternances. projects : projets personnels ou académiques. Pour chacun :
  title, organisation, period, summary (1 à 2 phrases avec les outils et résultats cités dans le CV).
- skills : compétences techniques citées, telles qu'écrites.
- languages : langues avec niveau si indiqué.
- availability : période et durée de stage recherchées si le CV les donne, sinon "".

CV :
<<<
{cv}
>>>"""

_ITEM = {
    "type": "object",
    "properties": {k: {"type": "string"} for k in ("title", "organisation", "period", "summary")},
    "required": ["title", "organisation", "period", "summary"],
}
SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "education": {"type": "array", "items": {"type": "string"}},
        "experiences": {"type": "array", "items": _ITEM},
        "projects": {"type": "array", "items": _ITEM},
        "skills": {"type": "array", "items": {"type": "string"}},
        "languages": {"type": "array", "items": {"type": "string"}},
        "availability": {"type": "string"},
    },
    "required": ["summary", "education", "experiences", "projects", "skills", "languages", "availability"],
}


def extract_profile(cv_text: str, llm) -> Profile:
    return Profile.model_validate(llm.chat_json(PROMPT.format(cv=cv_text), SCHEMA))


def profile_text(profile: Profile) -> str:
    """What is embedded to compare the profile with offers."""
    parts = [profile.summary, *profile.education]
    parts += [f"{e.title} {e.organisation} : {e.summary}" for e in profile.experiences + profile.projects]
    parts.append("Compétences : " + ", ".join(profile.skills))
    return "\n".join(p for p in parts if p)


def profile_skills(profile: Profile, cv_text: str) -> list[str]:
    """Canonical skills shown by the CV (the raw text catches what the summary may have dropped)."""
    return find_skills(cv_text + "\n" + profile_text(profile), implied=True)
