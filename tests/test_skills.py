from jobs.skills import find_skills


def test_find_skills():
    text = "Compétences : Python, SQL, PyTorch, Hugging Face, Docker, Power BI, anglais courant."
    assert find_skills(text) == [
        "Python",
        "SQL",
        "PyTorch",
        "Hugging Face / Transformers",
        "Docker",
        "Power BI",
        "Anglais",
    ]


def test_no_false_positives():
    assert find_skills("La société Acme SAS recrute. Voir le tableau suivant.") == []
    assert find_skills("JavaScript") == ["JavaScript / TypeScript"]  # not Java


def test_accents_and_spellings():
    assert "NLP" in find_skills("Traitement automatique du langage")
    assert "LLM / IA générative" in find_skills("IA GÉNÉRATIVE")
    assert "Data visualisation" in find_skills("création de tableaux de bord")


def test_implied_skills_for_a_cv():
    assert "Machine learning" not in find_skills("scikit-learn")
    assert {"Machine learning", "Deep learning"} <= set(find_skills("PyTorch", implied=True))
