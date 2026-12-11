"""Unit tests of the Habit Streak Tracker API.

MongoDB is replaced by an in-memory fake, so the tests need no database
and run the same way on a laptop and in the GitLab CI pipeline.
"""
# pylint: disable=redefined-outer-name
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

import main

TODAY = date(2026, 12, 10)
TODAY_ISO = TODAY.isoformat()


def day(offset):
    """Return the ISO string of TODAY minus `offset` days."""
    return (TODAY - timedelta(days=offset)).isoformat()


class FakeCursor:  # pylint: disable=too-few-public-methods
    """Mimics the only pymongo cursor method used by the API."""

    def __init__(self, docs):
        self.docs = docs

    def sort(self, *_args):
        """Return the documents unchanged (already in insertion order)."""
        return self.docs


class FakeCollection:
    """In-memory replacement for the MongoDB `habits` collection."""

    def __init__(self):
        self.docs = {}

    def insert_one(self, doc):
        """Store a document and return an object with its new id."""
        new_id = ObjectId()
        self.docs[new_id] = {"_id": new_id, **doc}
        return SimpleNamespace(inserted_id=new_id)

    def find(self):
        """Return a cursor over all documents."""
        return FakeCursor(list(self.docs.values()))

    def find_one(self, query):
        """Return the document with the given _id, or None."""
        return self.docs.get(query["_id"])

    def update_one(self, query, operation):
        """Apply the two MongoDB operators used by the API."""
        doc = self.docs[query["_id"]]
        if "$addToSet" in operation:
            value = operation["$addToSet"]["dates"]
            if value not in doc["dates"]:
                doc["dates"].append(value)
        if "$pull" in operation:
            doc["dates"].remove(operation["$pull"]["dates"])

    def delete_one(self, query):
        """Delete a document and report how many were removed."""
        removed = self.docs.pop(query["_id"], None)
        return SimpleNamespace(deleted_count=int(removed is not None))


@pytest.fixture
def client(monkeypatch):
    """Test client whose database is an empty in-memory fake."""
    monkeypatch.setattr(main, "habits", FakeCollection())
    return TestClient(main.app)


def create(client, name="Read 20 pages"):
    """Create a habit through the API and return its JSON."""
    return client.post("/api/habits", json={"name": name}).json()


def toggle(client, habit_id, offset):
    """Toggle the day `offset` days before TODAY and return the response."""
    return client.post(
        f"/api/habits/{habit_id}/toggle",
        params={"day": day(offset), "today": TODAY_ISO},
    )


# ---------- Streak logic ----------

def test_streak_empty():
    """No completed date means no streak."""
    assert main.compute_streak([], TODAY) == 0


def test_streak_three_consecutive_days():
    """Today, yesterday and the day before give a streak of 3."""
    assert main.compute_streak([day(0), day(1), day(2)], TODAY) == 3


def test_streak_still_alive_from_yesterday():
    """A streak ending yesterday is still counted."""
    assert main.compute_streak([day(1), day(2)], TODAY) == 2


def test_streak_broken_when_last_date_too_old():
    """If neither today nor yesterday is done, the streak is 0."""
    assert main.compute_streak([day(2), day(3)], TODAY) == 0


def test_streak_stops_at_first_gap():
    """Counting stops at the first missing day."""
    assert main.compute_streak([day(0), day(1), day(3)], TODAY) == 2


def test_streak_ignores_duplicates():
    """The same date stored twice is counted once."""
    assert main.compute_streak([day(0), day(0), day(1)], TODAY) == 2


# ---------- API ----------

def test_health_returns_replica_name(client):
    """The health route answers and names the replica in a header."""
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert "x-served-by" in response.headers


def test_create_and_list(client):
    """A created habit appears in the list with a streak of 0."""
    created = create(client)
    assert created["name"] == "Read 20 pages"
    response = client.get("/api/habits", params={"today": TODAY_ISO})
    assert response.status_code == 200
    assert [habit["id"] for habit in response.json()] == [created["id"]]
    assert response.json()[0]["streak"] == 0


def test_create_rejects_empty_name(client):
    """An empty name is refused by validation (422)."""
    assert client.post("/api/habits", json={"name": ""}).status_code == 422


def test_toggle_adds_then_removes_a_day(client):
    """Toggling a day twice checks then unchecks it."""
    habit_id = create(client)["id"]
    first = toggle(client, habit_id, 0).json()
    assert first["dates"] == [TODAY_ISO]
    assert first["streak"] == 1
    second = toggle(client, habit_id, 0).json()
    assert second["dates"] == []
    assert second["streak"] == 0


def test_streak_resets_after_unchecking_a_day(client):
    """Removing a day in the middle breaks the chain."""
    habit_id = create(client)["id"]
    for offset in (0, 1, 2):
        toggle(client, habit_id, offset)
    assert client.get("/api/habits", params={"today": TODAY_ISO}).json()[0]["streak"] == 3
    assert toggle(client, habit_id, 1).json()["streak"] == 1


def test_toggle_future_day_is_rejected(client):
    """Checking a future day returns 400."""
    habit_id = create(client)["id"]
    response = toggle(client, habit_id, -1)
    assert response.status_code == 400


def test_toggle_unknown_habit(client):
    """A valid but unknown id returns 404."""
    assert toggle(client, str(ObjectId()), 0).status_code == 404


def test_invalid_id_returns_404(client):
    """A malformed id returns 404 on toggle and delete."""
    assert toggle(client, "not-an-id", 0).status_code == 404
    assert client.delete("/api/habits/not-an-id").status_code == 404


def test_default_today_is_server_date(client):
    """Without the `today` parameter, the server date is used."""
    habit_id = create(client)["id"]
    response = client.post(
        f"/api/habits/{habit_id}/toggle", params={"day": date.today().isoformat()}
    )
    assert response.status_code == 200
    assert response.json()["streak"] == 1
    assert client.get("/api/habits").status_code == 200


def test_delete_habit(client):
    """Deleting returns 204, deleting again returns 404."""
    habit_id = create(client)["id"]
    assert client.delete(f"/api/habits/{habit_id}").status_code == 204
    assert client.delete(f"/api/habits/{habit_id}").status_code == 404
