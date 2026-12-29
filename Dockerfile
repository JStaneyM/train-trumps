# The container that Cloudflare starts every morning (see wrangler.jsonc and src/index.js).
# It holds only the code. The pictures and tables are downloaded from the private R2 bucket as the job needs them.
FROM python:3.11-slim

# Liberation Sans has the same letter widths as the Arial used on the Mac, so the posts look the same.
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-liberation \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-cloud.txt ./
RUN pip install --no-cache-dir -r requirements-cloud.txt

COPY config.yaml ./
COPY assets ./assets
COPY trumps ./trumps

ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "trumps.cloud_job"]
