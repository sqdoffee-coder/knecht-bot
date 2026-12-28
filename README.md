# Knecht

Persönlicher Telegram-Bot (Oberfläche auf Russisch) mit Mini App für genau eine Person:

- Zusammenfassung am Abend und Morgen: Wetter, Kleidung, Termine, Verbindungen
- eigene Routen: meldet sich nur bei Ausfall, Verspätung oder geplatztem Umstieg und schlägt Ersatz vor
- Regenwarnung vor dem Losgehen, Termin-Erinnerungen, Bürotage pro Woche
- optional: Überwachung eines k3s-Homelabs über Prometheus

![Avatar](assets/avatar/c-butler.png)

## Daten

Fahrpläne: [Transitous](https://transitous.org/sources/), Kartendaten © [OpenStreetMap](https://www.openstreetmap.org/copyright).
Wetter: [Open-Meteo](https://open-meteo.com/). Beide sind nur für nicht kommerzielle Nutzung kostenlos.

## Setup und Tests

```
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m pytest -q
```

Lokal ohne Telegram: `python -m pendler.main --dev`. Deployment: [deploy/README.md](deploy/README.md).

## Konfiguration (env)

- `BOT_TOKEN`, `ALLOWED_USER_ID` — Pflicht
- `CONTACT_URL` — steht im User-Agent, so verlangt es [Transitous](https://transitous.org/api/)
- `WEATHER_POINTS` — JSON, erster Punkt Zuhause, letzter Arbeit
- `WEBAPP_URL` — HTTPS-Adresse der Mini App (optional)
- `PROMETHEUS_URL` — optional; leer = keine Serverüberwachung
- `DB_PATH` (Default `/data/pendler.db`), `WEB_PORT` (Default `8080`)
