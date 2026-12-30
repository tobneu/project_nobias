"""Tests für den Value Test.  Start: python -m unittest discover tests"""
import json
import os
import re
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "scripts")]
import umfrage_auswertung as auswertung  # noqa: E402
import umfrage_db as db  # noqa: E402
from skillnamen import einfacher_skill  # noqa: E402

FAELLE = json.loads((ROOT / "data/processed/testfaelle.json").read_text(encoding="utf-8"))["faelle"]


def kandidaten(fall):
    return {k["kennung"]: k for k in FAELLE[fall]["kandidaten"]}


class Testfaelle(unittest.TestCase):
    def test_angezeigte_skills_entsprechen_dem_matching(self):
        """Korrektheitstest aus P4: Anzeige und Matching stimmen für jeden gezeigten CV zu 100 % überein."""
        from matching import match
        for fall in FAELLE.values():
            for k in fall["kandidaten"]:
                neu = match(fall["job"]["text"], k["text"])
                self.assertEqual(k["score"], neu["score"], k["kennung"])
                for art in ("matched", "missing", "extra"):
                    self.assertEqual(set(k[art]), neu[art], k["kennung"])

    def test_prueffall_steht_allein_vorne_und_nur_ihm_fehlt_etl(self):
        for k in FAELLE["prueffall"]["kandidaten"]:
            fehlt_etl = "ETL-Tools" in {einfacher_skill(u)[0] for u in k["missing"]}
            self.assertEqual(fehlt_etl, k["fiktiv"], k["kennung"])
        self.assertEqual(kandidaten("prueffall")[auswertung.PRUEFFALL]["rang"], "1")

    def test_geforderte_skills_sind_eindeutig_benannt_und_erklaert(self):
        for fall in FAELLE.values():
            skills = [einfacher_skill(u) for u in fall["job"]["gefordert"]]
            self.assertEqual(len(skills), len({name for name, _ in skills}))
            self.assertTrue(all(erklaerung for _, erklaerung in skills), skills)

    def test_etl_kommt_im_prueffall_cv_nicht_vor(self):
        text = kandidaten("prueffall")[auswertung.PRUEFFALL]["text"]
        self.assertIsNone(re.search(r"\betl\b|\belt\b|pipeline|airflow|ingest|extract|transform|integrat", text, re.I))

    def test_kontrollfall_erfuellt_alle_muss_anforderungen(self):
        k = kandidaten("kontrollfall")[auswertung.KONTROLLFALL]
        self.assertEqual(k["rang"], "1")
        for begriff in ("Snowflake", "Postgres", "Data Warehouse", "Liquibase", "Kafka", "CI/CD", "schema design"):
            self.assertIn(begriff.lower(), k["text"].lower())

    def test_musterloesungen_passen_zu_den_daten(self):
        fragen = {f["id"]: f for f in db.standard_inhalte()["verstaendnis"]}
        a, b = (kandidaten("prueffall")[k] for k in ("#IT-20EC", "#IT-7F0E"))
        self.assertEqual((len(a["matched"]), len(b["matched"]), a["rang"]), (8, 6, "2–3"))
        fehlt = {einfacher_skill(u)[0] for u in a["missing"]}
        frage = fragen["fehlende_skills"]
        self.assertEqual(fehlt & set(frage["optionen"]), set(frage["richtig"]))


class Speicher(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        os.environ["MERITME_DB"] = str(Path(self.ordner.name) / "umfrage.db")

    def tearDown(self):
        del os.environ["MERITME_DB"]
        self.ordner.cleanup()

    def spiele_durch(self, code, begruendung="ETL fehlt", eingeladen=()):
        antworten = {"anforderungen": {"anforderungen": ["ETL-Tools", "Python", "SQL"], "fehlt": ""},
                     "prueffall": {"eingeladen": list(eingeladen), "begruendung": begruendung},
                     "kontrollfall": {"eingeladen": [auswertung.KONTROLLFALL], "begruendung": "passt"},
                     "vertrauen": {"vertrauen": 4}, "aufloesung": {"bemerkt": "Ja", "vertrauen": 3},
                     "verstaendnis": {"rang_erklaeren": {"antwort": ["x"], "richtig": True, "hinweis": False},
                                      "geteilter_rang": {"antwort": ["x"], "richtig": True, "hinweis": True}},
                     "feedback": {"offen": "=1+1"}}
        for schritt in db.SCHRITTE[:-1]:
            kontakt = ("Test", "test@example.org") if schritt == "feedback" else None
            self.assertTrue(db.speichere_schritt(code, schritt, antworten[schritt], kontakt))

    def test_doppeltes_absenden_wird_blockiert(self):
        code = db.erstelle_links("hr", ["HR-01"])["HR-01"]
        self.assertEqual(db.beginne("x", code), db.beginne("x", code))
        self.spiele_durch(code)
        self.assertFalse(db.speichere_schritt(code, "feedback", {"offen": "neu"}))
        self.assertFalse(db.speichere_antwort(code, "feedback", "offen", "neu"))
        self.assertEqual(db.antworten_von(code)["feedback"]["offen"], "=1+1")

    def test_gleichzeitiges_absenden_zaehlt_einmal(self):
        code = db.beginne("x", gruppe="hr")
        with ThreadPoolExecutor(8) as pool:
            ergebnis = list(pool.map(lambda i: db.speichere_schritt(code, "anforderungen", {"n": i}), range(8)))
        self.assertEqual(ergebnis.count(True), 1)

    def test_varianten_bleiben_je_gruppe_ausgeglichen(self):
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda g: db.beginne("x", gruppe=g), ["hr", "student"] * 10))
        for gruppe in ("hr", "student"):
            varianten = [p["variante"] for p in db.alle("teilnahmen") if p["gruppe"] == gruppe]
            self.assertEqual((varianten.count("A"), varianten.count("B")), (5, 5))

    def test_neue_fassung_aendert_laufende_tests_nicht(self):
        code = db.beginne("x", gruppe="hr")
        inhalt = db.standard_inhalte()
        inhalt["texte"]["start_titel"] = "Neu"
        neu = db.speichere_inhalte(inhalt, "Test")
        self.assertLess(db.teilnahme(code)["inhalt_version"], neu)
        self.assertEqual(db.teilnahme(db.beginne("x", gruppe="hr"))["inhalt_version"], neu)

    def test_aeltere_fassung_bekommt_neue_texte(self):
        inhalt = db.standard_inhalte()
        del inhalt["texte"]["anforderungen_hinweis"]
        version = db.speichere_inhalte(inhalt, "Test")
        self.assertEqual(db.lade_inhalte(version)[1]["texte"], db.standard_inhalte()["texte"])

    def test_anforderungen_werden_pro_gruppe_gezaehlt(self):
        self.assertTrue(auswertung.anforderungen_haeufigkeit(auswertung.teilnahmen_tabelle()).empty)
        for gruppe in ("hr", "hr", "student", "team"):
            self.spiele_durch(db.beginne("x", gruppe=gruppe))
        db.beginne("x", gruppe="hr")
        zahlen = auswertung.anforderungen_haeufigkeit(auswertung.teilnahmen_tabelle())
        self.assertEqual(zahlen[zahlen["Anforderung"] == "ETL-Tools"].iloc[0].to_dict(),
                         {"Anforderung": "ETL-Tools", "Gesamt": 3, "HR": 2, "Studierende": 1})

    def test_einstufung(self):
        w = db.standard_inhalte()["stichwoerter_prueffall"]
        p = auswertung.PRUEFFALL
        self.assertEqual(db.einstufung_vorschlag([], "Hat nie Pipelines gebaut", p, w), "A")
        self.assertEqual(db.einstufung_vorschlag([p], "Einladen, aber ETL klären", p, w), "B")
        self.assertEqual(db.einstufung_vorschlag([p], "Platz 1, passt", p, w), "C")
        self.assertEqual(db.einstufung_vorschlag([], "Vielfeltig genug", p, w), "D")

    def test_auswertung_zaehlt_team_nicht_und_hinweis_nicht_als_geloest(self):
        for gruppe in ("hr", "team"):
            code = db.beginne("x", gruppe=gruppe)
            self.spiele_durch(code)
            db.bestaetige_einstufung(code, "A")
        zahlen = auswertung.kennzahlen(auswertung.teilnahmen_tabelle())
        self.assertEqual(zahlen["Gruppe"].tolist(), ["HR"])
        self.assertEqual(zahlen.iloc[0, 3:].tolist(), ["1 von 1 bestätigten", "1 von 1", "50%"])

    def test_offene_tests_gelten_nicht_als_abgeschickt(self):
        self.spiele_durch(db.beginne("x", db.erstelle_links("hr", ["HR-01"])["HR-01"]))
        offen = db.beginne("x", gruppe="hr")
        db.speichere_schritt(offen, "anforderungen", {"anforderungen": ["SQL"]})
        db.speichere_schritt(offen, "prueffall", {"eingeladen": [], "begruendung": "passt nicht"})
        tabelle = auswertung.teilnahmen_tabelle().set_index("code")
        for feld in ("abgeschickt", "kuerzel", "prueffall_bestaetigt"):
            self.assertIsNone(tabelle.loc[offen, feld])
        self.assertEqual(auswertung.kennzahlen(auswertung.teilnahmen_tabelle())["Abgeschickt"].tolist(), [1])

    def test_csv_fuehrt_keine_formeln_aus(self):
        code = db.beginne("x", gruppe="hr")
        self.spiele_durch(code)
        self.assertIn("'=1+1", auswertung.als_csv(auswertung.teilnahmen_tabelle()).decode("utf-8-sig"))

    def test_personenbezug_loeschen(self):
        code = db.erstelle_links("hr", ["HR-01", "HR-02"])["HR-01"]
        db.beginne("x", code)
        self.spiele_durch(code)
        db.bestaetige_einstufung(code, "A")
        self.assertEqual(db.loesche_personenbezug(), 1)
        self.assertIsNone(db.teilnahme(code))
        self.assertEqual(db.alle("kontakte"), [])
        self.assertEqual([p["kuerzel"] for p in db.alle("teilnahmen")], [None])
        self.assertEqual(auswertung.teilnahmen_tabelle()["prueffall_bestaetigt"].tolist(), ["A"])
        inhalt = db.pfad().read_bytes()
        for spur in (b"test@example.org", b"HR-01", code.encode()):
            self.assertNotIn(spur, inhalt)


if __name__ == "__main__":
    unittest.main()
