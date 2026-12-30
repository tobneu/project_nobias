"""Lesbare Skill-Namen und die Regel für unsichere Treffer.

Steht in einer eigenen Datei, damit die Testseite sie nutzen kann, ohne das Sprachmodell zu laden.
"""
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd

ESCO_SKILLS_FILE = Path(__file__).resolve().parents[1] / "data/raw/esco/skills_en.csv"
UNSICHER_BIS = 0.55      # ESCOX-Treffer knapp über der Schwelle 0,5 gelten als unsicher (zur Prüfung anzeigen)


@lru_cache(maxsize=1)
def skill_name_by_uri() -> dict:
    skills = pd.read_csv(ESCO_SKILLS_FILE, usecols=["conceptUri", "preferredLabel"])
    return dict(zip(skills["conceptUri"], skills["preferredLabel"]))


def ist_unsicher(nachweise: list) -> bool:
    """Nur von ESCOX gefunden und knapp über der Schwelle -> sollte ein Mensch prüfen."""
    return bool(nachweise) and all(n["quelle"] == "ESCOX" and n["aehnlichkeit"] < UNSICHER_BIS for n in nachweise)


def anzeige_name(uri_or_label: str) -> str:
    """Kurzer Anzeigename: 'Python (computer programming)' -> 'Python'. Eigene Namen in ANZEIGE_NAMEN."""
    label = skill_name_by_uri().get(uri_or_label, uri_or_label)
    return ANZEIGE_NAMEN.get(label, re.sub(r"\s*\(.*?\)", "", label).strip())


def einfacher_skill(uri: str) -> tuple[str, str]:
    """Deutscher Name und kurze Erklärung für den Value Test. Ohne Eintrag: normaler Anzeigename."""
    return EINFACHE_SKILLS.get(skill_name_by_uri().get(uri, uri), (anzeige_name(uri), ""))


# Für lange ESCO-Namen, die im Dashboard schwer lesbar sind (nach Bedarf ergänzen)
ANZEIGE_NAMEN = {
    "data extraction, transformation and loading tools": "ETL-Tools",
    "tools for software configuration management": "Versionskontrolle / Konfigurationsmanagement",
    "database management systems": "Datenbanksysteme",
}

# Alle geforderten Skills der beiden Testfälle, eigene Übersetzung. Die Testpersonen kommen nicht aus der IT.
EINFACHE_SKILLS = {
    "SQL": ("SQL", "Sprache, um Daten aus Datenbanken abzufragen"),
    "query languages": ("Abfragesprachen", "Sprachen zum Abfragen von Daten, SQL ist die bekannteste"),
    "Python (computer programming)": ("Python", "verbreitete Programmiersprache, oft für Datenarbeit"),
    "database management systems": ("Datenbanksysteme", "Software, die Daten speichert und verwaltet, z. B. MySQL"),
    "PostgreSQL": ("PostgreSQL", "ein verbreitetes Datenbanksystem"),
    "data extraction, transformation and loading tools":
        ("ETL-Tools", "Werkzeuge, die Daten aus verschiedenen Quellen holen, umwandeln und laden"),
    "business intelligence": ("Business Intelligence", "Daten für Berichte und Entscheidungen aufbereiten"),
    "data engineering": ("Data Engineering", "Systeme bauen, die große Datenmengen sammeln und verarbeiten"),
    "data warehouse": ("Data Warehouse", "zentraler Datenspeicher für Berichte und Analysen"),
    "implement data warehousing techniques":
        ("Data-Warehouse-Techniken", "Daten im zentralen Speicher so ordnen, dass man sie gut auswerten kann"),
    "data models": ("Datenmodelle", "beschreiben, wie Daten aufgebaut sind und zusammenhängen"),
    "integrate ICT data": ("Daten zusammenführen", "Daten aus mehreren Quellen zu einer Sicht verbinden"),
    "manage standards for data exchange":
        ("Standards für Datenaustausch", "festlegen, wie Daten von einem Format ins andere kommen"),
    "propose ICT solutions to business problems":
        ("IT-Lösungen vorschlagen", "für Probleme im Unternehmen passende IT-Lösungen finden"),
    "solution deployment": ("Software ausrollen", "fertige Software installieren und in Betrieb nehmen"),
    "use automatic programming": ("Code automatisch erzeugen", "Programmcode mit Werkzeugen aus Vorgaben erzeugen"),
    "web services": ("Webservices", "Schnittstellen, über die Programme im Internet Daten austauschen"),
}
