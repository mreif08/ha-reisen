FROM python:3.13-slim
# Unsichtbarer Browser zum Zeichnen der Filme; steht zuerst, damit Updates der App ihn nicht neu laden
RUN apt-get update && apt-get install -y --no-install-recommends chromium curl ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
RUN pip install --no-cache-dir "aiohttp>=3.11,<4" tzdata imageio-ffmpeg
# Karten-Bibliothek und Schriften liegen lokal in der App, der Browser lädt sie nicht aus dem Netz
RUN set -e; mkdir -p static/lib static/fonts; cd /tmp; \
  get() { curl -fsSL -o p.tgz "https://registry.npmjs.org/$1/-/$2.tgz"; rm -rf package; tar xzf p.tgz; }; \
  get maplibre-gl maplibre-gl-6.23.1; \
  cp package/dist/maplibre-gl.mjs package/dist/maplibre-gl-worker.mjs package/dist/maplibre-gl.css /srv/static/lib/; \
  get @fontsource/barlow barlow-6.0.1; \
  cp package/files/barlow-latin-400-normal.woff2 package/files/barlow-latin-600-normal.woff2 /srv/static/fonts/; \
  get @fontsource/barlow-condensed barlow-condensed-6.0.1; \
  cp package/files/barlow-condensed-latin-600-normal.woff2 /srv/static/fonts/; \
  rm -rf /tmp/*
COPY app ./app
COPY static ./static
CMD ["python3", "-u", "-m", "app.main"]
