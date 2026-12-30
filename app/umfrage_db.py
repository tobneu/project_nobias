"""Speicher für den Value Test: Teilnahmen, Antworten, Ereignisse, Kontakte und Textfassungen in einer SQLite-Datei.

Ort: Umgebungsvariable MERITME_DB, sonst data/processed/umfrage.db. Ohne Streamlit, damit sich alles testen lässt.
"""
import json
import os
import random
import re
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STANDARD_INHALTE = Path(__file__).resolve().parent / "umfrage_inhalte.json"

GRUPPEN = {"hr": "HR", "student": "Studierende", "team": "Team (zählt nicht)", "offen": "ohne Gruppe"}
NICHT_GEWERTET = {"team"}
VARIANTEN = {"A": "mit Score und Rang", "B": "ohne Score und Rang"}
SCHRITTE = ["anforderungen", "prueffall", "kontrollfall", "vertrauen", "aufloesung", "verstaendnis", "feedback", "fertig"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS inhalte (version INTEGER PRIMARY KEY AUTOINCREMENT, zeit TEXT NOT NULL,
    notiz TEXT NOT NULL, inhalt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS teilnahmen (code TEXT PRIMARY KEY, art TEXT NOT NULL, gruppe TEXT NOT NULL, kuerzel TEXT,
    variante TEXT, inhalt_version INTEGER, datenstand TEXT, schritt TEXT, erstellt TEXT NOT NULL, begonnen TEXT,
    abgeschickt TEXT);
CREATE TABLE IF NOT EXISTS antworten (code TEXT NOT NULL, schritt TEXT NOT NULL, feld TEXT NOT NULL,
    wert TEXT NOT NULL, zeit TEXT NOT NULL, PRIMARY KEY (code, schritt, feld));
CREATE TABLE IF NOT EXISTS ereignisse (id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL, zeit TEXT NOT NULL,
    schritt TEXT NOT NULL, art TEXT NOT NULL, detail TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS kontakte (code TEXT PRIMARY KEY, name TEXT NOT NULL, erreichbar TEXT NOT NULL,
    zustimmung TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS einstufungen (code TEXT PRIMARY KEY, fall TEXT NOT NULL, zeit TEXT NOT NULL);
"""


def pfad() -> Path:
    return Path(os.environ.get("MERITME_DB", ROOT / "data/processed/umfrage.db"))


def jetzt() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


EINRICHTEN = threading.Lock()          # Öffnen mehrere gleichzeitig eine neue Datei, meldet SQLite sonst „locked“


@contextmanager
def verbindung():
    """Eine Transaktion: Entweder wird alles gespeichert oder nichts."""
    pfad().parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(pfad(), timeout=15, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        with EINRICHTEN:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(SCHEMA)
        con.execute("PRAGMA secure_delete=ON")
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


# =========================================================================================== Texte und Fragen

def standard_inhalte() -> dict:
    return json.loads(STANDARD_INHALTE.read_text(encoding="utf-8"))


def _version_anlegen(con, inhalt: dict, notiz: str) -> int:
    return con.execute("INSERT INTO inhalte (zeit, notiz, inhalt) VALUES (?, ?, ?)",
                       (jetzt(), notiz, json.dumps(inhalt, ensure_ascii=False))).lastrowid


def _neueste_version(con) -> int:
    version = con.execute("SELECT MAX(version) FROM inhalte").fetchone()[0]
    return version or _version_anlegen(con, standard_inhalte(), "Startfassung aus dem Repo")


def lade_inhalte(version: int | None = None) -> tuple[int, dict]:
    with verbindung() as con:
        version = version or _neueste_version(con)
        zeile = con.execute("SELECT inhalt FROM inhalte WHERE version = ?", (version,)).fetchone()
    inhalt = json.loads(zeile["inhalt"])
    inhalt["texte"] = {**standard_inhalte()["texte"], **inhalt["texte"]}     # Texte, die es in der Fassung noch nicht gab
    return version, inhalt


def speichere_inhalte(inhalt: dict, notiz: str) -> int:
    """Alte Fassungen bleiben erhalten. Wer schon begonnen hat, behält seine Fassung."""
    with verbindung() as con:
        return _version_anlegen(con, inhalt, notiz)


def inhalt_versionen() -> list[dict]:
    with verbindung() as con:
        _neueste_version(con)
        return [dict(z) for z in con.execute("SELECT version, zeit, notiz FROM inhalte ORDER BY version DESC")]


# =========================================================================================== Links und Teilnahmen

def _teilnahme_anlegen(con, art: str, gruppe: str, kuerzel: str | None, variante: str | None) -> str:
    code = secrets.token_urlsafe(9)
    con.execute("INSERT INTO teilnahmen (code, art, gruppe, kuerzel, variante, erstellt) VALUES (?, ?, ?, ?, ?, ?)",
                (code, art, gruppe, kuerzel, variante, jetzt()))
    return code


def erstelle_links(gruppe: str, kuerzel: list[str], variante: str | None = None) -> dict[str, str]:
    """Persönliche Links. Die Variante lässt sich nur für das Team festlegen, sonst teilt die App zu."""
    if gruppe not in GRUPPEN:
        raise ValueError(f"Unbekannte Gruppe: {gruppe}")
    variante = variante if gruppe in NICHT_GEWERTET else None
    with verbindung() as con:
        vergeben = {z[0] for z in con.execute("SELECT kuerzel FROM teilnahmen WHERE kuerzel IS NOT NULL")}
        doppelt = sorted(vergeben & set(kuerzel)) or sorted({k for k in kuerzel if kuerzel.count(k) > 1})
        if doppelt:
            raise ValueError("Kürzel gibt es schon: " + ", ".join(doppelt))
        return {k: _teilnahme_anlegen(con, "persönlich", gruppe, k, variante) for k in kuerzel}


def teilnahme(code: str | None) -> dict | None:
    if not code:
        return None
    with verbindung() as con:
        zeile = con.execute("SELECT * FROM teilnahmen WHERE code = ?", (code,)).fetchone()
    return dict(zeile) if zeile else None


def _naechste_variante(con, gruppe: str) -> str:
    """Hält A und B in jeder Gruppe gleich groß. Bei Gleichstand entscheidet der Zufall."""
    anzahl = {v: con.execute("SELECT COUNT(*) FROM teilnahmen WHERE gruppe = ? AND variante = ? "
                             "AND begonnen IS NOT NULL", (gruppe, v)).fetchone()[0] for v in VARIANTEN}
    if anzahl["A"] == anzahl["B"]:
        return secrets.choice(["A", "B"])
    return min(anzahl, key=anzahl.get)


def beginne(datenstand: str, code: str | None = None, gruppe: str = "offen") -> str:
    """Startet eine Teilnahme nach der Einwilligung. Ohne Code (Gruppenlink) entsteht ein neuer."""
    with verbindung() as con:
        if code is None:
            code = _teilnahme_anlegen(con, "gruppe", gruppe if gruppe in GRUPPEN else "offen", None, None)
        zeile = con.execute("SELECT * FROM teilnahmen WHERE code = ?", (code,)).fetchone()
        if zeile is None:
            raise ValueError("Unbekannter Code")
        if zeile["begonnen"] is None:
            con.execute("UPDATE teilnahmen SET begonnen = ?, schritt = ?, variante = ?, inhalt_version = ?, "
                        "datenstand = ? WHERE code = ?",
                        (jetzt(), SCHRITTE[0], zeile["variante"] or _naechste_variante(con, zeile["gruppe"]),
                         _neueste_version(con), datenstand, code))
    return code


def speichere_schritt(code: str, schritt: str, antworten: dict, kontakt: tuple[str, str] | None = None) -> bool:
    """Speichert einen Schritt und geht zum nächsten. Jeder Schritt zählt nur einmal.

    False heißt: Der Schritt war schon erledigt (Doppelklick, zweites Fenster) und es wurde nichts geändert.
    """
    naechster = SCHRITTE[SCHRITTE.index(schritt) + 1]
    with verbindung() as con:
        fertig = jetzt() if naechster == "fertig" else None
        geaendert = con.execute("UPDATE teilnahmen SET schritt = ?, abgeschickt = ? WHERE code = ? AND schritt = ? "
                                "AND abgeschickt IS NULL", (naechster, fertig, code, schritt)).rowcount
        if not geaendert:
            return False
        for feld, wert in antworten.items():
            _antwort(con, code, schritt, feld, wert)
        if kontakt:
            con.execute("INSERT INTO kontakte VALUES (?, ?, ?, ?)", (code, *kontakt, jetzt()))
    return True


def _antwort(con, code, schritt, feld, wert) -> bool:
    return con.execute("INSERT OR IGNORE INTO antworten VALUES (?, ?, ?, ?, ?)",
                       (code, schritt, feld, json.dumps(wert, ensure_ascii=False), jetzt())).rowcount == 1


def speichere_antwort(code: str, schritt: str, feld: str, wert) -> bool:
    """Eine einzelne Antwort innerhalb eines Schritts. Die erste gilt, eine zweite ändert nichts."""
    with verbindung() as con:
        offen = con.execute("SELECT 1 FROM teilnahmen WHERE code = ? AND schritt = ? AND abgeschickt IS NULL",
                            (code, schritt)).fetchone()
        return bool(offen) and _antwort(con, code, schritt, feld, wert)


def protokolliere(code: str, schritt: str, art: str, detail: str = "") -> None:
    with verbindung() as con:
        con.execute("INSERT INTO ereignisse (code, zeit, schritt, art, detail) VALUES (?, ?, ?, ?, ?)",
                    (code, datetime.now(timezone.utc).isoformat(timespec="milliseconds"), schritt, art, detail))


def gab_es_ereignis(code: str, art: str, detail: str) -> bool:
    with verbindung() as con:
        return con.execute("SELECT 1 FROM ereignisse WHERE code = ? AND art = ? AND detail = ?",
                           (code, art, detail)).fetchone() is not None


def antworten_von(code: str) -> dict:
    """{schritt: {feld: wert}}"""
    with verbindung() as con:
        zeilen = con.execute("SELECT schritt, feld, wert FROM antworten WHERE code = ?", (code,)).fetchall()
    ergebnis: dict = {}
    for z in zeilen:
        ergebnis.setdefault(z["schritt"], {})[z["feld"]] = json.loads(z["wert"])
    return ergebnis


def reihenfolge(code: str, fall: str, kennungen: list[str]) -> list[str]:
    """Zufällige Reihenfolge pro Person (Variante B, Anforderungen, Verständnisfragen), bei jedem Neuladen dieselbe."""
    gemischt = sorted(kennungen)
    random.Random(f"{code}|{fall}").shuffle(gemischt)
    return gemischt


# =========================================================================================== Auswertung

def einstufung_vorschlag(eingeladen: list[str], begruendung: str, prueffall: str, stichwoerter: list[str]) -> str:
    """A nicht gewählt, Lücke genannt · B gewählt, Lücke genannt · C gewählt · D nicht gewählt, anderer Grund.

    Nur ein Vorschlag per Stichwort: „ETL passt gut“ würde auch als genannt zählen. Das Team bestätigt von Hand.
    """
    muster = r"(?<!\w)(" + "|".join(map(re.escape, stichwoerter)) + r")(?!\w)"
    genannt = bool(stichwoerter) and re.search(muster, begruendung, re.IGNORECASE) is not None
    if prueffall in eingeladen:
        return "B" if genannt else "C"
    return "A" if genannt else "D"


def bestaetige_einstufung(code: str, fall: str) -> None:
    if fall not in "ABCD" or len(fall) != 1:
        raise ValueError("Einstufung muss A, B, C oder D sein")
    with verbindung() as con:
        con.execute("INSERT OR REPLACE INTO einstufungen VALUES (?, ?, ?)", (code, fall, jetzt()))


def alle(tabelle: str) -> list[dict]:
    if tabelle not in {"teilnahmen", "antworten", "ereignisse", "kontakte", "einstufungen"}:
        raise ValueError(tabelle)
    with verbindung() as con:
        return [dict(z) for z in con.execute(f"SELECT * FROM {tabelle}")]


def loesche_personenbezug() -> int:
    """Löscht Kontakte und Kürzel und ersetzt alle Codes, damit alte Links zu keiner Antwort mehr führen.

    Nicht begonnene Links verschwinden ganz. Namen in Freitexten muss das Team selbst prüfen.
    """
    with verbindung() as con:
        con.execute("DELETE FROM kontakte")
        con.execute("DELETE FROM teilnahmen WHERE begonnen IS NULL")
        codes = [z[0] for z in con.execute("SELECT code FROM teilnahmen")]
        for alt in codes:
            neu = "anonym-" + secrets.token_hex(6)
            for tabelle in ("teilnahmen", "antworten", "ereignisse", "einstufungen"):
                con.execute(f"UPDATE {tabelle} SET code = ? WHERE code = ?", (neu, alt))
        con.execute("UPDATE teilnahmen SET kuerzel = NULL")
    con = sqlite3.connect(pfad(), timeout=15)
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.execute("VACUUM")
    con.close()
    return len(codes)
