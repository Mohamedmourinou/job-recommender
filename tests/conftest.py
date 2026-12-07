"""A fake LLM and fake Adzuna answers: the tests need neither network nor API keys."""

import hashlib
import re

import numpy as np
import pytest

from jobs.skills import SKILLS, find_skills

VOCAB = list(SKILLS)


class FakeLLM:
    """Embeddings from the skills a text names (similar texts -> similar vectors); canned JSON answers."""

    def __init__(self):
        self.calls = 0
        self.prompts: list[str] = []
        self.letters: list[dict] = []  # answers for the writing prompts, in order
        self.temperatures: list[float] = []
        self.headers: list[dict] = []  # answers for the tailored CV's title and profile, in order

    def embed(self, texts, kind):
        self.calls += 1
        out = []
        for t in texts:
            v = np.array([1.0 if s in find_skills(t) else 0.0 for s in VOCAB] + [0.3], dtype=np.float32)
            out.append(v / np.linalg.norm(v))
        return np.array(out)

    def chat_json(self, prompt, schema, temperature=0.0):
        self.calls += 1
        self.temperatures.append(temperature)
        self.prompts.append(prompt)
        if "profil structuré" in prompt:
            cv = prompt.split("<<<")[1]
            return {
                "summary": "Étudiante en master d'IA.",
                "education": ["Master IA"],
                "experiences": [],
                "projects": [{"title": "Assistant RAG", "organisation": "", "period": "", "summary": cv[:200]}],
                "skills": find_skills(cv),
                "languages": ["anglais"],
                "availability": "",
            }
        if "Tu adaptes le TITRE" in prompt:
            return self.headers.pop(0)
        if "Choisis dans son CV" in prompt:
            return {
                "facts": [
                    {"fact": "Projet RAG", "evidence": "Assistant RAG", "link": "IA générative"},
                    {"fact": "Stage chez Airbus", "evidence": "stage chez Airbus", "link": "inventé"},
                ]
            }
        return self.letters.pop(0)


@pytest.fixture
def fake_llm():
    return FakeLLM()


def adzuna_result(i: int, title: str, company: str = "Acme", description: str = "Python, SQL et LLM.") -> dict:
    return {
        "id": str(i),
        "title": title,
        "company": {"display_name": company},
        "location": {"display_name": "Paris, Ile-de-France", "area": ["France", "Ile-de-France", "Paris"]},
        "description": description,
        "created": f"2026-11-{10 + i % 20:02d}T08:00:00Z",
        "redirect_url": f"https://www.adzuna.fr/details/{i}",
    }


def letter_answer(text: str, claims: list[tuple[str, str]]) -> dict:
    return {"letter": text, "claims": [{"claim": c, "evidence": e} for c, e in claims]}


def words(n: int) -> str:
    return " ".join(["mot"] * n)


def offer_id(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:6]


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text)
