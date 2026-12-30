# MeritMe-Dashboard für Coolify: python -m streamlit run app/meritme_app.py, Port 8501
FROM python:3.11-slim

WORKDIR /app
ENV PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1 HF_HOME=/app/.hf

RUN pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu \
 && pip install sentence-transformers==6.1.0 esco-skill-extractor==0.1.18 streamlit==1.68.0 \
                pandas==3.0.6 numpy==2.4.6 pyarrow==26.0.1 huggingface_hub

COPY data/raw/esco data/raw/esco
COPY data/processed/jobmarket_data-engineer_180cv_2026-10-20.parquet data/processed/
COPY scripts/matching.py scripts/
COPY app/nachweis.py app/skillnamen.py app/

# Aus den Djinni-Rohdaten (rund 360 MB) nur die Dokumente des eingefrorenen Markts übernehmen
ARG MARKET=data/processed/jobmarket_data-engineer_180cv_2026-10-20.parquet
ARG CVS=hf://datasets/lang-uk/recruitment-dataset-candidate-profiles-english@86255174c6c378a2b52cd7e81d79002c64d899a6/data/train-00000-of-00001.parquet
ARG JOBS=hf://datasets/lang-uk/recruitment-dataset-job-descriptions-english@b56a6054c10f1266a141e37c8df66c79ff2863af/data/train-00000-of-00001.parquet
RUN mkdir -p data/raw/djinni && python -c "import pandas as pd; \
ids = set(pd.read_parquet('$MARKET')['id']); \
keep = lambda src, cols, dst: pd.read_parquet(src, columns=cols).loc[lambda df: df['id'].isin(ids)].to_parquet(dst, index=False); \
keep('$CVS', ['id', 'Position', 'Highlights', 'Moreinfo', 'English Level', 'Experience Years'], 'data/raw/djinni/cv_profiles_en.parquet'); \
keep('$JOBS', ['id', 'Position', 'Long Description'], 'data/raw/djinni/job_postings_en.parquet')" \
 && python -c "import pandas as pd; print({f: len(pd.read_parquet('data/raw/djinni/' + f)) for f in ['cv_profiles_en.parquet', 'job_postings_en.parquet']})"

# Modell laden, ESCO-Embeddings und Skills des Markts vorab berechnen, damit der erste Aufruf schnell ist
RUN cd app && python -c "from nachweis import label_market, load_market; print(len(label_market(load_market())))"

# Auswahlaufgaben für den Value Test vorab berechnen
COPY app/bausteine.py app/
COPY app/testfaelle app/testfaelle
COPY scripts/build_testfaelle.py scripts/
RUN python scripts/build_testfaelle.py

# Zur Laufzeit alles aus dem Image, keine Anfragen an Hugging Face
ENV HF_HUB_OFFLINE=1

# Antworten des Value Tests: In Coolify muss unter /data ein Volume liegen. Fehler nur ins Log, nicht auf die Seite.
RUN mkdir -p /data
ENV MERITME_DB=/data/umfrage.db STREAMLIT_CLIENT_SHOW_ERROR_DETAILS=none

COPY .streamlit .streamlit
COPY app app

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["python", "-m", "streamlit", "run", "app/meritme_app.py", \
     "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
