import io

import pytest
from docx import Document

from jobs.cv import extract_profile, profile_skills, read_cv

CV = "Master IA, Université de Lyon.\nProjet : assistant RAG avec FastAPI et Docker.\n" + "Python, SQL, PyTorch. " * 12


def test_read_text_and_markdown():
    assert read_cv(CV.encode(), "cv.md").startswith("Master IA")


def test_read_docx_with_tables():
    doc = Document()
    doc.add_paragraph(CV)
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Compétences : Kafka"
    buffer = io.BytesIO()
    doc.save(buffer)
    text = read_cv(buffer.getvalue(), "cv.docx")
    assert "assistant RAG" in text and "Kafka" in text


def test_rejects_unknown_format_and_empty_text():
    with pytest.raises(ValueError, match="Format"):
        read_cv(b"...", "cv.odt")
    with pytest.raises(ValueError, match="scanné"):
        read_cv(b"Nom Prenom", "cv.txt")


def test_profile_and_skills(fake_llm):
    profile = extract_profile(CV, fake_llm)
    skills = profile_skills(profile, CV)
    assert {"Python", "SQL", "PyTorch", "RAG", "Docker", "Deep learning", "LLM / IA générative"} <= set(skills)
