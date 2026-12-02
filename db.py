"""SQLite schema and connection helpers shared by ingest.py and server.py."""
import os
import sqlite3

DB_PATH = os.environ.get(
    "LICITACIONES_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "licitaciones.db")
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS procesos (
    id          TEXT PRIMARY KEY,   -- "<fuente>:<id en el portal>"
    fuente      TEXT NOT NULL,      -- S1 = SECOP I, S2 = SECOP II
    entidad     TEXT,
    nit         TEXT,
    depto       TEXT,
    ciudad      TEXT,
    numero      TEXT,
    titulo      TEXT,
    objeto      TEXT,
    cuantia     REAL,
    modalidad   TEXT,
    estado      TEXT,
    tipo        TEXT,
    unspsc      TEXT,
    unspsc_nombre TEXT,
    fecha       TEXT,               -- publicación, YYYY-MM-DD
    cierre      TEXT,               -- recepción de ofertas, si el portal la informa
    contratista TEXT,
    valor_adjudicado REAL,
    url         TEXT,
    actualizado TEXT
);
CREATE INDEX IF NOT EXISTS procesos_fecha ON procesos(fecha DESC);
CREATE INDEX IF NOT EXISTS procesos_fuente_fecha ON procesos(fuente, fecha DESC);
CREATE INDEX IF NOT EXISTS procesos_depto ON procesos(depto, fecha DESC);
CREATE INDEX IF NOT EXISTS procesos_modalidad ON procesos(modalidad, fecha DESC);
CREATE INDEX IF NOT EXISTS procesos_estado ON procesos(estado, fecha DESC);
CREATE INDEX IF NOT EXISTS procesos_cuantia ON procesos(cuantia);
CREATE INDEX IF NOT EXISTS procesos_unspsc ON procesos(unspsc);

CREATE VIRTUAL TABLE IF NOT EXISTS procesos_fts USING fts5(
    entidad, titulo, objeto, numero, contratista,
    content='procesos', content_rowid='rowid',
    tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS procesos_ai AFTER INSERT ON procesos BEGIN
    INSERT INTO procesos_fts(rowid, entidad, titulo, objeto, numero, contratista)
    VALUES (new.rowid, new.entidad, new.titulo, new.objeto, new.numero, new.contratista);
END;
CREATE TRIGGER IF NOT EXISTS procesos_ad AFTER DELETE ON procesos BEGIN
    INSERT INTO procesos_fts(procesos_fts, rowid, entidad, titulo, objeto, numero, contratista)
    VALUES ('delete', old.rowid, old.entidad, old.titulo, old.objeto, old.numero, old.contratista);
END;
CREATE TRIGGER IF NOT EXISTS procesos_au AFTER UPDATE ON procesos BEGIN
    INSERT INTO procesos_fts(procesos_fts, rowid, entidad, titulo, objeto, numero, contratista)
    VALUES ('delete', old.rowid, old.entidad, old.titulo, old.objeto, old.numero, old.contratista);
    INSERT INTO procesos_fts(rowid, entidad, titulo, objeto, numero, contratista)
    VALUES (new.rowid, new.entidad, new.titulo, new.objeto, new.numero, new.contratista);
END;

CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor TEXT);
"""


def connect(readonly=False):
    if readonly:
        con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, check_same_thread=False)
    else:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        con = sqlite3.connect(DB_PATH)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.executescript(SCHEMA)
    con.row_factory = sqlite3.Row
    return con
