from datetime import UTC, datetime

import numpy as np

from jobs.match import match, semantic
from jobs.models import Offer


def offer(description: str, kind: str = "stage") -> Offer:
    return Offer(
        id="x", source="manuel", title="Stage", description=description, kind=kind,
        created=datetime(2026, 11, 1, tzinfo=UTC),
    )  # fmt: skip


def unit(*xs):
    v = np.array(xs, dtype=np.float32)
    return v / np.linalg.norm(v)


def test_semantic_rescaling():
    assert semantic(0.1) == 0 and semantic(0.9) == 1
    assert 0 < semantic(0.45) < 1


def test_skills_found_and_missing():
    m = match(offer("Python, SQL et Spark"), unit(1, 0), unit(1, 0), ["Python", "SQL"])
    assert m.skills_found == ["Python", "SQL"] and m.skills_missing == ["Spark"]
    assert m.coverage == 2 / 3


def test_closer_texts_score_higher():
    p = unit(1, 0)
    assert match(offer("…"), unit(1, 0.2), p, []).score > match(offer("…"), unit(0.3, 1), p, []).score


def test_one_skill_is_weak_evidence():
    """A cut description naming one skill the CV has must not outrank a well-covered long one."""
    p = unit(1, 0)
    one = match(offer("Python"), unit(1, 0.5), p, ["Python", "SQL", "Spark", "Docker"])
    four = match(offer("Python, SQL, Spark, Docker"), unit(1, 0.5), p, ["Python", "SQL", "Spark", "Docker"])
    assert four.score > one.score


def test_kind_lowers_the_score():
    p = unit(1, 0)
    assert match(offer("…", "stage"), p, p, []).score > match(offer("…", "alternance"), p, p, []).score
