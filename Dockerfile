# The server: the app's API and the 20-clip test. The pages are on Vercel.
# Voices and links live on the volume mounted at /data, never in the image.
# To run a station or a validator on a subnet instead: docker build --build-arg EXTRAS=[chain]
FROM python:3.12-slim
ARG EXTRAS=
RUN apt-get update -q && apt-get install -yq --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/* && useradd --system --no-create-home app
WORKDIR /app
COPY pyproject.toml requirements.lock ./
COPY packages packages
COPY benchmark benchmark
COPY station station
COPY validator validator
RUN pip install --no-cache-dir -c requirements.lock -e ".${EXTRAS}"
COPY docker-start.sh /docker-start.sh
ENV REGENESYS_DATA=/data/gate1 REGENESYS_APP_DATA=/data/app PORT=8000 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
# HOME is somewhere the app may look and write once root's powers are gone. The Bittensor library keeps a small cache there.
# A volume arrives owned by root, so root hands it over and then gives up its powers. ffmpeg reads strangers' files.
ENTRYPOINT ["sh", "-c", "mkdir -p /data && chown -R app:app /data && exec setpriv --reuid=app --regid=app --clear-groups --no-new-privs --inh-caps=-all \"$@\"", "--"]
CMD ["sh", "/docker-start.sh"]
