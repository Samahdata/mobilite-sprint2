# Path B — container for Cloud Run Jobs. One run = one invocation of the pipeline.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 REQUIRE_REMOTE=1
COPY requirements-prod.txt .
RUN pip install --no-cache-dir -r requirements-prod.txt
COPY src ./src
COPY sql ./sql
COPY tools ./tools
# The practice bronze files (≈ 23 MB, no secrets) travel with the image so the scheduled job is reproducible
# without network access to bixi.com; demo files for the gated-failure evidence are generated at build time.
# Real seasons: run with  --season YYYY --month MM --download  (zip fetched into the ephemeral disk at run time).
COPY data/bronze/bixi ./data/bronze/bixi
COPY data/bronze/weather ./data/bronze/weather
RUN python tools/make_demo_files.py
# Secrets (MONGODB_URI, DATABASE_URL) come from Secret Manager as environment variables — never from the image.
ENTRYPOINT ["python", "-m", "src.run_pipeline"]
CMD ["--sample"]
