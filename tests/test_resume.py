from datetime import UTC, datetime
from pathlib import Path

import pytest

from jobs.models import Offer
from jobs.resume import (
    Experience,
    check_header,
    embed_cached,
    first_sentence,
    limit_bold,
    load_master,
    order_skills,
    page_text,
    tailor,
)
from jobs.store import Store

MASTER = Path(__file__).resolve().parents[1] / "samples" / "cv_maitre_exemple.json"
FIRST = "Étudiante en Master 2 Intelligence Artificielle à l'Université de Lyon."


@pytest.fixture
def cv():
    return load_master(MASTER)


def offer(title: str, description: str) -> Offer:
    return Offer(
        id="manuel:1",
        source="manuel",
        title=title,
        company="Acme",
        description=description,
        created=datetime(2026, 12, 1, tzinfo=UTC),
        kind="stage",
    )


DATA_ENGINEER = offer(
    "Stage Data Engineer <script>",
    "Vous construirez des pipelines de données avec Airflow, dbt et PostgreSQL, en Python et SQL. Docker apprécié.",
)


def header(title: str, profile: str, projects: list[int]) -> dict:
    return {"title": title, "profile": profile, "projects": projects}


GOOD = header(
    "Data Engineer – pipelines de données, Airflow et SQL",
    f"{FIRST} Un stage de data analyst en <b>Python et SQL</b> et un projet de pipeline <b>Airflow</b> et "
    "PostgreSQL avec des tests de qualité dbt, puis des tableaux de bord Power BI et Streamlit.",
    [4, 5, 1],
)


def test_first_sentence(cv):
    assert first_sentence(cv.profile) == FIRST


def test_check_header_accepts_facts_of_the_master(cv):
    check = check_header(GOOD["title"], GOOD["profile"], cv)
    assert check.ok, check.problems


@pytest.mark.parametrize(
    ("title", "profile", "problem"),
    [
        (GOOD["title"], GOOD["profile"] + " Expérience de Kubernetes.", "compétence absente du CV : Kubernetes"),
        (GOOD["title"], GOOD["profile"] + " Gain de 35 %.", "chiffre absent du CV : 35"),
        (GOOD["title"], GOOD["profile"].replace("Étudiante", "Diplômée"), "la première phrase"),
        ("Data Engineer – gouvernance et Snowflake", GOOD["profile"], "domaines du titre absents du CV"),
        (GOOD["title"], GOOD["profile"].replace("<b>", "<i>").replace("</b>", "</i>"), "balise non autorisée"),
        (GOOD["title"], GOOD["profile"] + " Stage en ingestion temps réel.", "repris de l'offre mais absents du CV"),
        (GOOD["title"], f"{FIRST} Un stage de <b>data engineering</b> avec Airflow et dbt.", "absent des stages"),
    ],
)
def test_check_header_refuses_what_the_master_does_not_say(cv, title, profile, problem):
    problems = check_header(title, profile, cv, "Stage : ingestion temps réel de données.").problems
    assert any(problem in p for p in problems), problems


def test_order_skills_puts_the_offer_first():
    items = ["Python", "Power BI", "Airflow", "Docker"]
    assert order_skills(items, {"Airflow", "Docker"}) == ["Airflow", "Docker", "Python", "Power BI"]


def test_tailor_uses_the_llm_choice_and_fits_one_page(cv, fake_llm):
    fake_llm.headers = [GOOD]
    result = tailor(cv, DATA_ENGINEER, fake_llm, Store(":memory:"))
    assert result.pages == 1 and result.pdf.startswith(b"%PDF")
    assert result.header.adapted and result.chosen_by == "llm"
    shown = [p["name"] for p in result.projects if p["shown"]]
    assert shown[0].startswith("Pipeline de données") and len(shown) == 3
    text = page_text(result.html)
    assert "Data Engineer – pipelines de données" in text and "Tableau de bord de la qualité" in text
    # Bullets are copied from the master, never rewritten; the markup of the offer is escaped.
    assert "Orchestré avec Airflow le chargement quotidien" in text
    assert "<script>" not in result.html and "&lt;script&gt;" in result.html
    assert {"Airflow", "dbt", "PostgreSQL"} <= set(result.shown_skills)
    # The skills the offer asks for come first in their line.
    assert "<b>Données :</b> PostgreSQL, Airflow, dbt, Docker" in result.html


def test_tailor_keeps_the_master_header_when_every_draft_fails(cv, fake_llm):
    bad = header("Data Engineer – Snowflake", f"{FIRST} Expert <b>Kubernetes</b> depuis 10 ans.", [9, 9])
    fake_llm.headers = [bad, bad, bad]
    result = tailor(cv, DATA_ENGINEER, fake_llm, Store(":memory:"))
    assert not result.header.adapted and result.header.title == cv.title
    assert any("Kubernetes" in p for p in result.header.problems)
    assert "Snowflake" not in result.html and "Kubernetes" not in page_text(result.html)
    # Invalid project numbers: the projects are chosen by the embeddings, the pipeline still comes first.
    assert result.chosen_by == "embeddings"
    assert result.projects[0]["name"].startswith("Pipeline de données")
    second = [p for p in fake_llm.prompts if "Tu adaptes le TITRE" in p][1]
    assert "refusée" in second and "Kubernetes" in second


def test_a_valid_title_is_kept_when_the_profile_fails(cv, fake_llm):
    bad_profile = header(GOOD["title"], f"{FIRST} Expert <b>Kubernetes</b>.", [4, 5, 1])
    fake_llm.headers = [bad_profile] * 3
    result = tailor(cv, DATA_ENGINEER, fake_llm, Store(":memory:"))
    assert not result.header.adapted
    assert result.header.title == GOOD["title"] and result.header.profile == cv.profile
    assert result.chosen_by == "llm"


def test_bullets_are_dropped_until_the_cv_fits_one_page(cv, fake_llm):
    long = "Analysé des données de réclamations en Python et SQL pour l'équipe actuariat, chaque semaine. " * 3
    cv.experiences.append(Experience(title="Stage", org="Exemple", period="2024", bullets=[long] * 8))
    fake_llm.headers = [GOOD]
    result = tailor(cv, DATA_ENGINEER, fake_llm, Store(":memory:"))
    assert result.pages == 1 and result.dropped
    assert page_text(result.html).count("Analysé des données") >= 2  # at least 2 bullets per experience


def test_embeddings_of_the_master_are_computed_once(fake_llm):
    store = Store(":memory:")
    first = embed_cached(["Python et SQL", "Airflow"], fake_llm, store)
    calls = fake_llm.calls
    again = embed_cached(["Airflow", "Python et SQL"], fake_llm, store)
    assert fake_llm.calls == calls
    assert (again[0] == first[1]).all()


def test_limit_bold_keeps_the_first_four():
    text = " ".join(f"<b>m{i}</b>" for i in range(6))
    assert limit_bold(text) == "<b>m0</b> <b>m1</b> <b>m2</b> <b>m3</b> m4 m5"
