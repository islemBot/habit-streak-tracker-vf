# Habit Streak Tracker: Nginx + FastAPI + MongoDB (Docker)

## Run
    docker compose up -d --build
    open http://localhost:8002         # app
    open http://localhost:8002/docs     # FastAPI Swagger UI

## Test load balancing
    for i in $(seq 1 9); do curl -s -o /dev/null -D - localhost:8002/api/health | grep -i x-served-by; done

## Test failover
    docker compose stop api2
    for i in $(seq 1 6); do curl -s localhost:8002/api/health; echo; done   # only api1 / api3 answer
    docker compose start api2

## Test persistence
    docker compose down && docker compose up -d      # streaks are still there (named volume)

## Test rate limiting
    for i in $(seq 1 200); do curl -s -o /dev/null -w "%{http_code}\n" localhost:8002/api/health; done | sort | uniq -c   # some 503
