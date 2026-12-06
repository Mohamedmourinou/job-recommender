from datetime import UTC, date, datetime

import numpy as np

from jobs.alert import digest
from jobs.models import Application, Offer, Profile
from jobs.store import Store


def test_digest_lists_new_fitting_offers_and_follow_ups():
    s = Store(":memory:")
    created = datetime(2026, 12, 1, tzinfo=UTC)
    offers = [
        Offer(id="a:1", source="adzuna", title="Stage IA", description="Python", kind="stage", created=created),
        Offer(id="a:2", source="adzuna", title="Stage hors sujet", description="…", kind="stage", created=created),
        Offer(id="a:3", source="adzuna", title="Stage déjà vu", description="Python", kind="stage", created=created),
    ]
    s.add_offers(offers)
    close, far = np.array([1, 0], dtype=np.float32), np.array([0, 1], dtype=np.float32)
    for offer_id, vector in (("a:1", close), ("a:2", far), ("a:3", close)):
        s.set_embedding(offer_id, vector, "h")
    s.save_profile("cv.md", "Python", Profile(), ["Python"], close)
    s.save_application(
        Application(offer_id="a:3", status="envoyee", applied_on=date(2026, 11, 20),
                    follow_up_on=date(2026, 11, 27), updated=datetime.now(UTC))
    )  # fmt: skip
    body, count = digest(s, {"a:1", "a:2"}, min_score=0.55, today=date(2026, 12, 7))
    assert count == 1
    assert "Stage IA" in body and "hors sujet" not in body
    assert "Stage déjà vu (envoyée le 20/11/2026)" in body
