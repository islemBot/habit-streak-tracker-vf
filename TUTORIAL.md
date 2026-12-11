# Tutorial: run the Habit Streak Tracker

## 1. Prerequisites
- **Docker Desktop** (Windows/macOS) or Docker Engine + Compose plugin (Linux). Check:
      docker --version
      docker compose version
- Make sure Docker Desktop is **running** (whale icon). Nothing else to install: no Python, no MongoDB.

## 2. Start the project
Open a terminal in the project folder (the one containing `docker-compose.yml`):

    docker compose up -d --build

The first run downloads the MongoDB, Python and Nginx images (a few minutes). Then check:

    docker compose ps          # 5 containers should be "running": mongo, api1, api2, api3, nginx

## 3. Use the app
- App: http://localhost:8002
- API docs (Swagger): http://localhost:8002/docs

Add a habit, click squares to check days. The bottom-right badge shows which replica answered.

## 4. The database is created automatically
No manual step. MongoDB creates `habits_db` / `habits` when you add your first habit.

**Optional: view data in MongoDB Compass**
1. Open Compass, click **Add new connection**.
2. URI: `mongodb://localhost:27021`, then **Connect**.
3. Open `habits_db` > `habits`: you will see your habits and their `dates` arrays.
(Port 27017 is exposed in docker-compose.yml only for this purpose, on your machine only.)

Without Compass:

    docker compose exec mongo mongosh habits_db --eval "db.habits.find().pretty()"

## 5. Tests for the report
**Load balancing** (answers should come from different replicas):

    for i in $(seq 1 9); do curl -s localhost:8002/api/health; echo; done
Windows PowerShell: `1..9 | % { curl.exe -s localhost:8002/api/health; "" }`

**Failover:**

    docker compose stop api2
    (repeat the loop above: only api1 and api3 answer, the app still works)
    docker compose start api2

**Persistence:**

    docker compose down          # removes containers, KEEPS the data volume
    docker compose up -d         # your habits and streaks are still there

**Rate limiting:**

    for i in $(seq 1 200); do curl -s -o /dev/null -w "%{http_code}\n" localhost:8002/api/health; done | sort | uniq -c
Some responses should be `503`.

**Logs** (useful screenshots):

    docker compose logs -f nginx
    docker compose logs api1

## 6. Stop / reset
    docker compose down            # stop, keep data
    docker compose down -v         # stop AND delete the database volume (fresh start)

## 7. Troubleshooting
| Problem | Fix |
|---|---|
| `port is already allocated` on 8002 | Change `"8002:80"` to `"8003:80"` in docker-compose.yml and use localhost:8003 |
| `port 27017 already allocated` | A local MongoDB is running: stop it, or remove the `ports` block of `mongo` |
| Page loads but API errors | `docker compose logs api1` to see the Python error |
| Changed `main.py` but nothing changed | Rebuild: `docker compose up -d --build` |
| Changed `nginx.conf` | `docker compose restart nginx` |
