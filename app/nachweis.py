"""Nachweis-Funktionen fürs Dashboard: wo steht ein Skill im CV, wie sicher ist er, wie heißt er lesbar.

Baut nur auf scripts/matching.py auf und ändert dort nichts. matching.py bleibt die einzige Stelle, an der Skills
berechnet werden; hier wird nur erklärt, woher ein Skill kommt.

Benutzt aus matching.py: extract_skills, find_skills_by_meaning, SKILL_PHRASE_PATTERN, SKILLS_BY_PHRASE, ESCOX,
ESCO_SKILLS, IT_SKILLS, NOISE_SKILLS. Wenn sich deren Namen oder Rückgabe ändern, muss nur diese Datei angepasst werden.
"""
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "scripts"))
from matching import (ESCO_SKILLS, ESCOX, IT_SKILLS, NOISE_SKILLS, SKILL_PHRASE_PATTERN, SKILLS_BY_PHRASE,  # noqa: E402
                      extract_skills, find_skills_by_meaning)

DJINNI_DIR = ROOT / "data/raw/djinni"
PROCESSED = ROOT / "data/processed"
MARKET_FILE = PROCESSED / "jobmarket_data-engineer_180cv_2026-10-20.parquet"   # eingefrorener Markt
LABEL_CACHE = PROCESSED / "labels_meritme.parquet"
UNSICHER_BIS = 0.55      # ESCOX-Treffer knapp über der Schwelle 0,5 gelten als unsicher (zur Prüfung anzeigen)
SKILL_NAME_BY_URI = dict(zip(ESCO_SKILLS["conceptUri"], ESCO_SKILLS["preferredLabel"]))


# =========================================================================================== Daten

def load_market(path: Path = MARKET_FILE) -> pd.DataFrame:
    """Markt-Parquet + Texte aus den Djinni-Rohdaten (Textdefinition wie in eda_jobmarket_final.ipynb)."""
    market = pd.read_parquet(path)
    cv = pd.read_parquet(DJINNI_DIR / "cv_profiles_en.parquet", columns=["id", "Position", "Highlights", "Moreinfo"])
    jobs = pd.read_parquet(DJINNI_DIR / "job_postings_en.parquet", columns=["id", "Position", "Long Description"])
    cv["text"] = cv[["Position", "Highlights", "Moreinfo"]].fillna("").agg("\n".join, axis=1).str.strip()
    jobs["text"] = jobs[["Position", "Long Description"]].fillna("").agg("\n".join, axis=1).str.strip()
    texts = pd.concat([cv[["id", "text"]], jobs[["id", "text"]]])
    market = market.merge(texts, on="id", how="left")
    missing = market["text"].isna().sum()
    if missing:
        raise ValueError(f"{missing} Dokumente ohne Text – fehlen die Djinni-Rohdaten in {DJINNI_DIR}?")
    return market


def label_market(market: pd.DataFrame) -> pd.DataFrame:
    """Hängt die Spalte `labels` (Menge von ESCO-URIs) an. ESCOX dauert ~0,1 s pro Text, daher Cache.

    Cache: data/processed/labels_meritme.parquet (nach id). Nach Änderungen an matching.py die Datei löschen.
    """
    known = {}
    if LABEL_CACHE.exists():
        cached = pd.read_parquet(LABEL_CACHE)
        known = dict(zip(cached["id"], cached["labels"].apply(set)))
    todo = market.loc[~market["id"].isin(known), ["id", "text"]]
    if len(todo):
        known.update((i, extract_skills(t)) for i, t in zip(todo["id"], todo["text"]))
        pd.DataFrame({"id": list(known), "labels": [sorted(v) for v in known.values()]}).to_parquet(LABEL_CACHE,
                                                                                                    index=False)
    return market.assign(labels=market["id"].map(known))


def it_skills() -> set:
    """Alle Skills, die matching.py finden kann (für manuelles Ergänzen)."""
    return IT_SKILLS - NOISE_SKILLS


# =========================================================================================== Nachweise

def _snippet(text: str, start: int, end: int, context: int) -> str:
    left, right = max(0, start - context), min(len(text), end + context)
    return ("…" if left else "") + " ".join(text[left:right].split()) + ("…" if right < len(text) else "")


def explain_labels(text: str, context: int = 40) -> dict:
    """Nachweis je Skill: wo im Text er gefunden wurde und von wem.

    Rückgabe: {uri: [{"quelle": "Wortsuche"|"ESCOX", "ausschnitt": str, "start": int|None, "ende": int|None,
                      "aehnlichkeit": float|None}, ...]}
    Die Schlüssel sind genau die Skills von extract_skills(text), der Nachweis ist also konsistent.
    """
    labels = extract_skills(text)
    proof = {uri: [] for uri in labels}

    for m in SKILL_PHRASE_PATTERN.finditer(text):                # Wortsuche: exakte Position im Text
        for uri in SKILLS_BY_PHRASE.get(m.group(1).lower(), ()):
            if uri in proof:
                proof[uri].append({"quelle": "Wortsuche", "ausschnitt": _snippet(text, m.start(1), m.end(1), context),
                                   "start": m.start(1), "ende": m.end(1), "aehnlichkeit": None})

    escox_uris = find_skills_by_meaning(text) & labels           # ESCOX: Phrase mit der höchsten Ähnlichkeit
    if escox_uris:
        frags = ESCOX._texts_to_tokens([text])[0]
        to_np = lambda x: x.detach().cpu().numpy() if hasattr(x, "detach") else np.asarray(x)
        emb = to_np(ESCOX._model.encode(frags, normalize_embeddings=True, convert_to_tensor=True))
        sim = emb @ to_np(ESCOX._skill_embeddings).T             # wie in ESCOX: normierte Vektoren, Skalarprodukt
        column = {uri: i for i, uri in enumerate(np.asarray(ESCOX._skill_ids))}
        for uri in escox_uris:
            k = int(sim[:, column[uri]].argmax())
            frag = frags[k].strip()
            start = text.find(frag) if frag else -1
            proof[uri].append({"quelle": "ESCOX", "ausschnitt": frag,
                               "start": start if start >= 0 else None,
                               "ende": start + len(frag) if start >= 0 else None,
                               "aehnlichkeit": float(sim[k, column[uri]])})
    return proof


def ist_unsicher(nachweise: list) -> bool:
    """Nur von ESCOX gefunden und knapp über der Schwelle -> sollte ein Mensch prüfen."""
    return bool(nachweise) and all(n["quelle"] == "ESCOX" and n["aehnlichkeit"] < UNSICHER_BIS for n in nachweise)


def anzeige_name(uri_or_label: str) -> str:
    """Kurzer Anzeigename: 'Python (computer programming)' -> 'Python'. Eigene Namen in ANZEIGE_NAMEN."""
    label = SKILL_NAME_BY_URI.get(uri_or_label, uri_or_label)
    return ANZEIGE_NAMEN.get(label, re.sub(r"\s*\(.*?\)", "", label).strip())


# Für lange ESCO-Namen, die im Dashboard schwer lesbar sind (nach Bedarf ergänzen)
ANZEIGE_NAMEN = {
    "data extraction, transformation and loading tools": "ETL-Tools",
    "tools for software configuration management": "Versionskontrolle / Konfigurationsmanagement",
    "database management systems": "Datenbanksysteme",
}
