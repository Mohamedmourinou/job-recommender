import pytest

from jobs.internship import classify


@pytest.mark.parametrize(
    ("title", "description", "expected"),
    [
        ("STAGE - Data Scientist H/F", "", "stage"),
        ("Stagiaire Data Analyst", "", "stage"),
        ("Data Engineer - Stage de fin d'études", "", "stage"),
        ("AI Engineer Internship", "", "stage"),
        ("Stage / Alternance - Data Engineer", "", "stage"),  # open to an intern
        ("Alternance - Data Analyst", "", "alternance"),
        ("Data Engineer Expérimenté (F/H)", "", "emploi"),
        ("Data Scientist", "Poste en CDI, 5 ans d'expérience.", "emploi"),
        ("Étude des applications de l'IA", "Contexte : l'IA transforme la supply chain…", "emploi"),
        ("Maître de stage - responsable data", "Vous encadrez les stagiaires.", "emploi"),
        ("Coach sportif", "Stages de football pendant les vacances.", "emploi"),
        ("Data Scientist (H/F)", "Pour un stage de 6 mois à partir de février.", "stage"),
    ],
)
def test_classify(title, description, expected):
    assert classify(title, description) == expected


def test_cut_description_is_left_to_check():
    """Adzuna cuts at 500 characters: no mention of an internship does not mean it is a job."""
    assert classify("Étude des applications de l'IA", "Contexte…", truncated=True) == "a_verifier"
    assert classify("Data Engineer Expérimenté", "…", truncated=True) == "emploi"
