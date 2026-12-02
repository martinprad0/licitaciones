# Figaro Licitaciones

**Fast full-text search over Colombia's public procurement (SECOP I and SECOP II).** 144,000+ tenders from the last 90 days in one table: search by keyword, entity or contractor, filter by department, procurement method, status, amount, date and UNSPSC code, and keep a watch list. It answers in milliseconds from a single SQLite file and has no dependencies beyond Python.

*Búsqueda rápida sobre la contratación pública de Colombia (SECOP I y II). Resumen en español [abajo](#en-español).*

![All tenders, newest first, with the daily publication chart and filters](docs/search.png)

![Search "software" in Antioquia, sorted by amount](docs/search-software.png)

## Why

SECOP's own portals are slow, split in two (SECOP I and SECOP II have different sites, fields and searches) and hard to filter. The data is open on [datos.gov.co](https://www.datos.gov.co), but as two Socrata datasets with different schemas. Licitaciones merges both into one normalised table with a proper text index, so a small business can find the tenders it can bid on in seconds.

## Features

- **One search over both portals**, accent-insensitive, prefix matching ("papeleria" finds "Papelería").
- **Filters**: department, city, procurement method, status, contract type, amount range, publication dates, UNSPSC prefix, "only open for bids".
- **Profiles and watch list** saved in the browser (no accounts, no tracking).
- **Shareable searches**: every filter lives in the URL.
- **Read-only, hardened server**: no write routes, strict Content-Security-Policy, `nosniff`, no referrer, path-traversal checks, caps on page size, offset and filter lengths.

## How it works

```
datos.gov.co (Socrata API)             ingest.py (every 6 h)                 server.py
  p6dx-8zbt  SECOP II processes ──┐   page through 20k rows at a time   ┌─ /api/procesos  search, filters, sort, pages
  f789-7hwg  SECOP I processes  ──┴─▶ normalise both schemas ─▶ SQLite ─┼─ /api/facetas   counts for the filter lists
                                      upsert, purge outside the window  └─ /api/resumen   totals and daily chart
                                      FTS5 index kept by triggers              + web/ (vanilla JS UI)
```

- `db.py`: schema. One `procesos` table plus an FTS5 index (`unicode61 remove_diacritics`) kept in sync by triggers.
- `ingest.py`: incremental sync by last-update date, upsert, and purge of rows older than the window.
- `server.py`: stdlib `ThreadingHTTPServer`; FTS tokens are quoted, so user text can never become FTS syntax; aggregate queries are cached for 5 minutes.
- `web/`: one page, no framework, no build step.

**Numbers** (laptop, 181 MB database, 144,027 rows): median API query 6.5 ms, slowest of 15 mixed queries 300 ms (cold cache).

## Run it

```sh
python3 ingest.py --dias 90     # first load (a few minutes); later runs are incremental
python3 server.py --port 8787   # http://127.0.0.1:8787
```

The database goes to `data/licitaciones.db` (override with `LICITACIONES_DB`). Python 3.10+ with SQLite FTS5 (included in standard builds).

With Docker:

```sh
docker build -t licitaciones .
docker run --rm -v lic:/data licitaciones python ingest.py --dias 90
docker run -d -p 8787:8787 -v lic:/data licitaciones
```

**Deploying** to a server: `deploy/deploy.sh <ssh-host>` copies the code and a consistent snapshot of the database, and installs two systemd user units (the server on `127.0.0.1:8787` and a timer that syncs every 6 hours). Put it behind a reverse proxy or tunnel.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

Covers the normalisation of both schemas, the search filters (including malformed input), the HTTP API, static files, path traversal and the absence of write routes.

## Roadmap

- Accounts and saved searches on the server, with a daily email of new matching tenders.
- Deadline calendar (`.ics`) for watched tenders.
- UNSPSC names and a category browser.

## En español

Buscador de procesos de contratación pública de Colombia sobre los datos abiertos de SECOP I y SECOP II. Python 3 sin dependencias: SQLite con FTS5, un trabajo de sincronización (`ingest.py`, cada 6 horas) y un servidor HTTP de solo lectura (`server.py`) que también sirve la interfaz de `web/`. Los perfiles (filtros guardados) y los seguimientos se guardan en el navegador.

    python3 ingest.py --dias 90     # primera carga; después es incremental
    python3 server.py --port 8787   # http://127.0.0.1:8787

Esta página no es un sitio oficial: verifica siempre el proceso en el portal de origen.

## License

MIT. Data: Colombia Compra Eficiente, published on datos.gov.co under its open-data terms.
