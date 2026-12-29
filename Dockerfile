FROM python:3.12-slim-trixie
RUN apt-get update \
 && apt-get install -y --no-install-recommends libreoffice-writer fonts-crosextra-carlito fonts-liberation \
 && (apt-get install -y --no-install-recommends fonts-liberation-sans-narrow || true) \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN mkdir -p static/vendor && python -c "from urllib.request import urlretrieve as ambil; \
cdn = 'https://cdn.jsdelivr.net/npm/'; \
ambil(cdn + 'pdfjs-dist@4.10.38/legacy/build/pdf.min.mjs', 'static/vendor/pdf.min.mjs'); \
ambil(cdn + 'pdfjs-dist@4.10.38/legacy/build/pdf.worker.min.mjs', 'static/vendor/pdf.worker.min.mjs'); \
ambil(cdn + '@fontsource-variable/hanken-grotesk@6.0.1/files/hanken-grotesk-latin-wght-normal.woff2', 'static/vendor/hanken-grotesk.woff2')"
COPY app.py arsip.py bc.py co.py db.py pindai.py spk.py ./
COPY dokumen dokumen
COPY templates templates
COPY static static
RUN useradd --create-home jalan
USER jalan
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=8s --start-period=40s --retries=3 CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/health', timeout=6)"
CMD ["gunicorn", "-k", "gthread", "-w", "2", "--threads", "8", "--timeout", "120", "-b", "0.0.0.0:8000", "app:app"]