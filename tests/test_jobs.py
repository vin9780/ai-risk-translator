import pytest
from fastapi.testclient import TestClient

from sqlalchemy import delete

from app.db import SessionLocal
from app.main import app
from app.tables import JobRenameRow, JobRow

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_names():
    """Each test starts from the original names and an empty audit trail."""
    reset()
    yield
    reset()


def reset():
    with SessionLocal() as db:
        db.execute(delete(JobRenameRow))
        for job in db.query(JobRow):
            job.name = job.id
        db.commit()


def name_of(job_id):
    return next(j["name"] for j in client.get("/jobs").json() if j["id"] == job_id)


def test_rename_with_reason_saves_and_audits():
    r = client.patch("/jobs/test_tor", json={"name": "Toronto Rates Desk", "reason": "Desk reorganisation"})
    assert r.status_code == 200
    assert r.json()["forced"] is False and r.json()["old_name"] == "test_tor"
    assert name_of("test_tor") == "Toronto Rates Desk"
    history = client.get("/jobs/test_tor/renames").json()
    assert history[0]["reason"] == "Desk reorganisation"


def test_rename_without_reason_is_rejected_and_not_saved():
    r = client.patch("/jobs/test_tor", json={"name": "No Reason Desk", "reason": "   "})
    assert r.status_code == 422
    assert name_of("test_tor") == "test_tor"
    assert client.get("/jobs/test_tor/renames").json() == []


def test_force_save_without_reason_is_saved_and_flagged():
    r = client.patch("/jobs/test_nyc", json={"name": "NY Desk", "force": True})
    assert r.status_code == 200 and r.json()["forced"] is True
    assert name_of("test_nyc") == "NY Desk"


def test_duplicate_name_rejected():
    r = client.patch("/jobs/test_nyc", json={"name": "TEST_TOR", "reason": "copy"})
    assert r.status_code == 409


def test_invalid_name_rejected():
    assert client.patch("/jobs/test_ldn", json={"name": "x", "reason": "too short"}).status_code == 422
    assert client.patch("/jobs/test_ldn", json={"name": "<script>", "reason": "bad"}).status_code == 422


def test_job_id_never_changes():
    client.patch("/jobs/test_ldn", json={"name": "London Desk", "reason": "clearer name"})
    assert client.get("/summary", params={"job": "test_ldn"}).status_code == 200


def test_rename_and_audit_are_stored_in_the_database():
    client.patch("/jobs/test_tor", json={"name": "Toronto Desk", "reason": "clearer name"})
    with SessionLocal() as db:
        assert db.get(JobRow, "test_tor").name == "Toronto Desk"
        assert db.query(JobRenameRow).count() == 1
