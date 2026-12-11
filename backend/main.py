"""
main.py: FastAPI backend of the Habit Streak Tracker.

Data model (one MongoDB document per habit):
    { "_id": ObjectId, "name": "Read 20 pages", "dates": ["2026-12-08", "2026-12-09"] }

MongoDB creates the database "habits_db" and the collection "habits" automatically
the first time we insert a document: nothing needs to be created by hand.
"""
import os
import socket
from datetime import date, timedelta

from bson import ObjectId                 # MongoDB's unique id type
from bson.errors import InvalidId         # raised when an id string is malformed
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field     # Pydantic validates incoming JSON
from pymongo import MongoClient           # official MongoDB driver

# The FastAPI application object. Uvicorn runs this ("main:app").
# title = name shown in the Swagger documentation at /docs
app = FastAPI(title="Habit Streak Tracker")

# ---- Database connection ----
# MONGO_URL comes from docker-compose.yml ("mongodb://mongo:27017").
# The fallback (localhost) is used when you run the app outside Docker.
# ["habits_db"]["habits"] = database "habits_db", collection "habits" (created lazily).
habits = MongoClient(os.getenv("MONGO_URL", "mongodb://localhost:27017"))["habits_db"]["habits"]

# Each container has its own hostname (api1, api2, api3). We send it back in a
# response header so we can PROVE that Nginx is balancing the load.
HOSTNAME = socket.gethostname()


@app.middleware("http")
async def add_replica_header(_request, call_next):
    """Runs on every request: adds the header 'X-Served-By: <replica name>' to the response."""
    response = await call_next(_request)
    response.headers["X-Served-By"] = HOSTNAME
    return response


class HabitIn(BaseModel):  # pylint: disable=too-few-public-methods
    """Shape of the JSON expected when creating a habit: {"name": "..."}.
    FastAPI rejects anything else automatically with a 422 error."""
    name: str = Field(min_length=1, max_length=60)


def compute_streak(dates: list[str], today: date) -> int:
    """Number of consecutive completed days ending today or yesterday.
    Example (today = Dec 10): [Dec 8, Dec 9, Dec 10] -> 3 ; [Dec 5, Dec 6] -> 0 (chain broken)."""
    if not dates:
        return 0
    # Step 1: convert "YYYY-MM-DD" strings to dates, remove duplicates (set), sort newest first
    days = sorted({date.fromisoformat(d) for d in dates}, reverse=True)
    # Step 2: if the latest check-in is older than yesterday, the streak is already broken
    if days[0] < today - timedelta(days=1):
        return 0
    # Step 3: walk backward; keep counting while two neighbours are exactly 1 day apart
    streak = 1
    for newer, older in zip(days, days[1:]):
        if (newer - older).days == 1:
            streak += 1
        else:
            break        # a gap was found: stop counting
    return streak


def to_json(doc: dict, today: date) -> dict:
    """Convert a MongoDB document into the JSON sent to the browser (id as string + streak)."""
    return {
        "id": str(doc["_id"]),
        "name": doc["name"],
        "dates": sorted(doc["dates"]),
        "streak": compute_streak(doc["dates"], today),
    }


def oid(habit_id: str) -> ObjectId:
    """Convert the id string from the URL into an ObjectId, or answer 404 if it is invalid."""
    try:
        return ObjectId(habit_id)
    except InvalidId:
        raise HTTPException(404, "Habit not found") from None


# ======================= API ROUTES =======================

@app.get("/api/health")
def health():
    """Simple check used for testing: also shows which replica answered."""
    return {"status": "ok", "served_by": HOSTNAME}


@app.get("/api/habits")
def list_habits(today: date | None = None):
    """Return all habits with their streak.
    'today' is sent by the browser (?today=2026-12-10) so the streak follows the USER's timezone;
    if missing, the server's date is used."""
    ref_day = today or date.today()
    return [to_json(doc, ref_day) for doc in habits.find().sort("_id", 1)]


@app.post("/api/habits", status_code=201)
def create_habit(body: HabitIn):
    """Create a habit. First insert = MongoDB creates the database and collection."""
    res = habits.insert_one({"name": body.name.strip(), "dates": []})
    return to_json(habits.find_one({"_id": res.inserted_id}), date.today())


@app.post("/api/habits/{habit_id}/toggle")
def toggle_day(habit_id: str, day: date, today: date | None = None):
    """Check or uncheck one day (?day=2026-12-10). Calling it twice undoes the first call."""
    ref_day = today or date.today()
    if day > ref_day:
        raise HTTPException(400, "Cannot check off a future day")
    _id, iso = oid(habit_id), day.isoformat()
    doc = habits.find_one({"_id": _id})
    if not doc:
        raise HTTPException(404, "Habit not found")
    # MongoDB atomic operators:
    #   $pull     -> remove the date from the array (if already done)
    #   $addToSet -> add the date only if it is not already there (no duplicates)
    change = {"$pull": {"dates": iso}} if iso in doc["dates"] else {"$addToSet": {"dates": iso}}
    habits.update_one({"_id": _id}, change)
    return to_json(habits.find_one({"_id": _id}), ref_day)


@app.delete("/api/habits/{habit_id}", status_code=204)
def delete_habit(habit_id: str):
    """Delete a habit permanently."""
    if habits.delete_one({"_id": oid(habit_id)}).deleted_count == 0:
        raise HTTPException(404, "Habit not found")
