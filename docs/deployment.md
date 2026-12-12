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
   sie weg. Für den Value Test müssen wir sie pro Person auf einem Volume speichern.

Lokal starten: `docker build -t meritme . && docker run -p 8501:8501 meritme`
