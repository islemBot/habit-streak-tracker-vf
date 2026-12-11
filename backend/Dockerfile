# Dockerfile: recipe to build the FastAPI image.
# small official Python image
FROM python:3.12-slim
# working folder inside the container
WORKDIR /app

# copy the dependency list first (Docker caches this layer,
COPY requirements.txt .
# so rebuilds are fast if only main.py changes)
RUN pip install --no-cache-dir -r requirements.txt

# copy the application code
COPY main.py .
# documentation: the app listens on 8000
EXPOSE 8000

# Start Uvicorn (the ASGI server) running the "app" object found in main.py.
# 0.0.0.0 = listen on all interfaces (required so other containers can reach it).
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
