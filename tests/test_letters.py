from datetime import UTC, datetime

from jobs.letters import check_letter, write_letter
from jobs.models import Offer

from .conftest import letter_answer, words

CV = "Master IA. Assistant RAG pour la documentation interne, évaluation sur 50 questions. Python, SQL."
OFFER = Offer(
    id="manuel:1", source="manuel", title="Stage IA générative", company="Acme Data",
    description="Stage de 6 mois : LLM, RAG, Python.", created=datetime(2026, 11, 1, tzinfo=UTC),
)  # fmt: skip


def test_check_accepts_a_faithful_letter():
    text = f"Madame, Monsieur, chez Acme, mon assistant RAG évalué sur 50 questions… {words(220)}"
    check = check_letter(text, [{"claim": "RAG", "evidence": "Assistant RAG pour la documentation"}], CV, OFFER)
    assert check.ok, check


def test_check_flags_problems():
    text = f"Chez [Entreprise], j'ai amélioré la précision de 35 % pendant 6 mois. {words(220)}"
    check = check_letter(text, [{"claim": "stage chez Airbus", "evidence": "stage chez Airbus"}], CV, OFFER)
    assert check.unsupported_claims == ["stage chez Airbus"]
    assert check.unknown_numbers == ["35"]  # 6 is in the offer
    assert check.placeholders == ["[Entreprise]"]
    assert not check.mentions_company and not check.ok


def test_too_short_letter_fails():
    assert not check_letter("Madame, Monsieur, Acme.", [], CV, OFFER).ok


def test_two_steps_keeps_only_facts_from_the_cv(fake_llm):
    good = letter_answer(f"Madame, Monsieur, Acme… {words(240)}", [("RAG", "Assistant RAG")])
    fake_llm.letters = [good]
    letter = write_letter(OFFER, CV, fake_llm)
    writing_prompt = fake_llm.prompts[-1]
    assert "Projet RAG" in writing_prompt and "Airbus" not in writing_prompt  # invented fact dropped
    assert letter.check.ok and fake_llm.calls == 2


def test_failed_check_is_rewritten_with_feedback(fake_llm):
    bad = letter_answer(f"Madame, Monsieur, chez Acme, 99 % de réussite. {words(240)}", [])
    good = letter_answer(f"Madame, Monsieur, Acme… {words(240)}", [])
    fake_llm.letters = [bad, good]
    letter = write_letter(OFFER, CV, fake_llm)
    assert "le nombre 99" in fake_llm.prompts[-1]
    assert letter.check.ok


def test_direct_method(fake_llm):
    fake_llm.letters = [letter_answer(f"Madame, Monsieur, Acme… {words(240)}", [("RAG", "Assistant RAG")])]
    assert write_letter(OFFER, CV, fake_llm, method="direct", attempts=1).check.ok
    assert fake_llm.calls == 1
