# The server: the app's API and the 20-clip test. The pages are on Vercel.
# Voices and links live on the volume mounted at /data, never in the image.
FROM python:3.12-slim
RUN apt-get update -q && apt-get install -yq --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY packages packages
COPY benchmark benchmark
COPY station station
COPY validator validator
RUN pip install --no-cache-dir -e .
ENV REGENESYS_DATA=/data/gate1 REGENESYS_APP_DATA=/data/app PORT=8000 PYTHONUNBUFFERED=1
# First start makes the links. Read them with: python benchmark/gate1.py links --base https://your-address
CMD ["sh", "-c", "[ -f $REGENESYS_DATA/gate1.sqlite ] || python benchmark/gate1.py setup ${GATE1_SETUP:-}; exec python -m station.hosted"]
