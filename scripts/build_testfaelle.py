"""Berechnet die beiden Auswahlaufgaben des Value Tests und schreibt sie nach data/processed/testfaelle.json.

Pro Aufgabe: eine echte Stelle, ein fiktiver CV aus app/testfaelle/ und die besten echten CVs aus der Bewerberliste.
Skills, Scores und Fundstellen kommen unverändert aus scripts/matching.py. Die Testseite liest nur die fertige Datei.

    python scripts/build_testfaelle.py
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "app"))
from nachweis import MARKET_FILE, explain_labels, label_market, load_market  # noqa: E402
from matching import compare_skills  # noqa: E402
from bausteine import rang_text, ranking  # noqa: E402

CV_DIR = ROOT / "app/testfaelle"
AUSGABE = ROOT / "data/processed/testfaelle.json"
LISTENLAENGE = 6

# fiktiver CV: hoher Score, aber ETL fehlt (Prüffall) bzw. alles Wichtige vorhanden (Kontrollfall)
FAELLE = {
    "prueffall": {"job_id": "31bff990-1eb3-5160-844a-05ec2d5ba843", "cv": "prueffall_cv.txt", "kennung": "#IT-9B4C"},
    "kontrollfall": {"job_id": "96d25346-883a-5d4a-8bcf-afc24393d443", "cv": "kontrollfall_cv.txt",
                     "kennung": "#IT-C27E"},
}


def kennung(doc_id: str) -> str:
    """Gleiche Kennungen wie im Dashboard."""
    return "#IT-" + hashlib.sha1(doc_id.encode()).hexdigest()[:4].upper()


def datenstand() -> str:
    """Kurzer Fingerabdruck von Markt, Matching und fiktiven CVs. Wird bei jeder Antwort mitgespeichert."""
    dateien = [MARKET_FILE, ROOT / "scripts/matching.py", *sorted(CV_DIR.glob("*.txt"))]
    return hashlib.sha1(b"".join(d.read_bytes() for d in dateien)).hexdigest()[:10]


def kandidat(name: str, text: str, gefordert: set, fiktiv: bool) -> dict:
    proof = explain_labels(text)
    ergebnis = compare_skills(gefordert, set(proof))
    return {"kennung": name, "fiktiv": fiktiv, "text": text, "score": ergebnis["score"],
            **{art: sorted(ergebnis[art]) for art in ("matched", "missing", "extra")}, "nachweise": proof}


def baue_fall(fall: dict, markt) -> dict:
    job = markt[(markt["role"] == "job") & (markt["id"] == fall["job_id"])].iloc[0]
    liste = markt[markt["role"] == "liste"]
    scores = liste["labels"].map(lambda labels: compare_skills(job["labels"], labels)["score"])
    beste = liste.assign(score=scores, kennung=liste["id"].map(kennung)) \
                 .sort_values(["score", "kennung"], ascending=[False, True]).head(LISTENLAENGE - 1)

    kandidaten = [kandidat(fall["kennung"], (CV_DIR / fall["cv"]).read_text(encoding="utf-8").strip(),
                           job["labels"], True)]
    kandidaten += [kandidat(cv["kennung"], cv["text"], job["labels"], False) for _, cv in beste.iterrows()]
    raenge = ranking([k["score"] for k in kandidaten])
    for k, rang, block in zip(kandidaten, raenge["rank"], raenge["block"]):
        k["rang"] = rang_text(rang, block)
    return {"job": {"id": job["id"], "titel": job["position"], "text": job["text"], "gefordert": sorted(job["labels"])},
            "kandidaten": kandidaten}


def main() -> None:
    markt = label_market(load_market())
    daten = {"datenstand": datenstand(), "faelle": {name: baue_fall(fall, markt) for name, fall in FAELLE.items()}}
    AUSGABE.write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")
    for name, fall in daten["faelle"].items():
        print(name, "·", fall["job"]["titel"])
        for k in fall["kandidaten"]:
            print(f"  {k['rang']:>4}  {k['kennung']}  {len(k['matched'])}/{len(fall['job']['gefordert'])}  {k['score']:.0%}")


if __name__ == "__main__":
    main()
