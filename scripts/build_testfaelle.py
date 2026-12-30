"""Berechnet die beiden Auswahlaufgaben des Value Tests und schreibt sie nach data/processed/testfaelle.json.

Stellen und Lebensläufe sind erfunden und liegen in app/testfaelle/<fall>/: stelle.txt und ein CV pro Kennung.
Skills, Scores und Fundstellen kommen unverändert aus scripts/matching.py. Die Testseite liest nur die fertige Datei.

    python scripts/build_testfaelle.py
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "app"))
from nachweis import explain_labels  # noqa: E402
from matching import compare_skills, extract_skills  # noqa: E402
from bausteine import rang_text, ranking  # noqa: E402

TEXTE = ROOT / "app/testfaelle"
AUSGABE = ROOT / "data/processed/testfaelle.json"
FAELLE = ("prueffall", "kontrollfall")          # hoher Score, aber das Wichtigste fehlt / Platz 1 passt wirklich


def datenstand() -> str:
    """Kurzer Fingerabdruck von Matching, Stellen und CVs. Wird bei jeder Teilnahme mitgespeichert."""
    dateien = [ROOT / "scripts/matching.py", *sorted(TEXTE.glob("*/*.txt"))]
    return hashlib.sha1(b"".join(d.read_bytes() for d in dateien)).hexdigest()[:10]


def kandidat(datei: Path, gefordert: set) -> dict:
    text = datei.read_text(encoding="utf-8").strip()
    proof = explain_labels(text)
    ergebnis = compare_skills(gefordert, set(proof))
    return {"kennung": "#" + datei.stem, "text": text, "score": ergebnis["score"],
            **{art: sorted(ergebnis[art]) for art in ("matched", "missing", "extra")}, "nachweise": proof}


def baue_fall(name: str) -> dict:
    stelle = (TEXTE / name / "stelle.txt").read_text(encoding="utf-8").strip()
    gefordert = extract_skills(stelle)
    kandidaten = [kandidat(datei, gefordert) for datei in sorted((TEXTE / name).glob("IT-*.txt"))]
    kandidaten.sort(key=lambda k: (-k["score"], k["kennung"]))
    raenge = ranking([k["score"] for k in kandidaten])
    for k, rang, block in zip(kandidaten, raenge["rank"], raenge["block"]):
        k["rang"] = rang_text(rang, block)
    return {"job": {"id": name, "titel": stelle.splitlines()[0], "text": stelle, "gefordert": sorted(gefordert)},
            "kandidaten": kandidaten}


def main() -> None:
    daten = {"datenstand": datenstand(), "faelle": {name: baue_fall(name) for name in FAELLE}}
    AUSGABE.write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")
    for name, fall in daten["faelle"].items():
        print(name, "·", fall["job"]["titel"])
        for k in fall["kandidaten"]:
            print(f"  {k['rang']:>4}  {k['kennung']}  {len(k['matched'])}/{len(fall['job']['gefordert'])}  {k['score']:.0%}")


if __name__ == "__main__":
    main()
