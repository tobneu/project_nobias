# Deployment des Dashboards

Seit 12.12.2026 läuft das Dashboard unter https://meritme.neumann.wtf.

1. Das `Dockerfile` installiert torch in der CPU-Version und die übrigen Pakete in denselben Versionen wie lokal.
   Aus Hugging Face holt es nur die 200 Djinni-Dokumente unseres eingefrorenen Markts, nicht die kompletten 360 MB.
2. Modell, ESCO-Embeddings und die Skills der Markt-Dokumente werden schon beim Bauen berechnet. Die laufende App
   braucht deshalb kein Internet und keine Rohdaten. An `app/` und `scripts/matching.py` mussten wir dafür nichts
   ändern.
3. Gehostet wird mit Coolify auf unserem eigenen Server (Projekt „MeritMe“, App `meritme-dashboard`). Coolify holt
   den Code über eine GitHub-App aus `github.com/tobneu/project_nobias` und baut nach jedem Push neu. Um HTTPS
   kümmert sich Coolify selbst.
4. Die App läuft auf Port 8501 mit maximal 1,5 GB RAM, gebraucht werden etwa 770 MB. Der Healthcheck steht im
   Dockerfile. Den von Coolify haben wir abgeschaltet, weil er curl braucht und das Image keins hat. Nach einem
   Neustart dauert der erste Aufruf etwa 30 Sekunden, danach lädt die Seite in 1 bis 3 Sekunden.
5. Prüfungen, die jemand in der App speichert (`reviews.json`), sehen alle Besucher, und bei jedem Redeploy sind
   sie weg.

## Value Test

Der Test läuft in derselben App unter `/survey`, die Verwaltung unter `/verwaltung`. Dort bearbeiten wir Texte und
Fragen, erstellen Links, lesen die Begründungen und laden die Antworten als CSV herunter.

Die Stellen und Lebensläufe sind erfunden und liegen in `app/testfaelle/`. Skills und Scores dazu berechnet
`scripts/build_testfaelle.py` beim Bauen mit unserem Matching. Wer dort etwas ändert, muss auch die Verständnisfragen
und die Auflösung in `app/umfrage_inhalte.json` prüfen.

Neue Texte aus dem Repo gelten nach dem Deploy automatisch, solange in der Verwaltung niemand eigene gespeichert hat.
Sonst dort auf „Startfassung aus dem Repo wiederherstellen“ klicken.

Vor dem ersten Deploy brauchen wir in Coolify zwei Dinge:

1. Unter „Persistent Storage“ ein Volume mit dem Zielpfad `/data`. Dort liegt die Datenbank `umfrage.db`. Ohne Volume
   sind die Antworten nach jedem Deploy weg, die Verwaltung zeigt dann eine Warnung.
2. Die Umgebungsvariable `MERITME_ADMIN_PASSWORT` mit einem langen Passwort. Ohne sie bleibt die Verwaltung gesperrt.

Am 28.02.2027 müssen wir in der Verwaltung den Personenbezug löschen, so steht es in der Einwilligung.

Lokal testen:

```
python scripts/build_testfaelle.py
MERITME_ADMIN_PASSWORT=test python -m streamlit run app/meritme_app.py
python -m unittest discover tests
```

## Lokal mit Docker

Lokal starten: `docker build -t meritme . && docker run -p 8501:8501 meritme`
