#!/usr/bin/env python3
"""Servidor HTTP de solo lectura: API JSON sobre la base SQLite y archivos estáticos de web/.

Uso:
    python3 server.py [--host 127.0.0.1] [--port 8787]
"""
import argparse
import datetime as dt
import json
import mimetypes
import os
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import db

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
COLUMNAS = ("id, fuente, entidad, depto, ciudad, numero, titulo, objeto, cuantia, modalidad, estado, tipo, "
            "unspsc, unspsc_nombre, fecha, cierre, contratista, valor_adjudicado, url")
ORDEN = {"fecha": "p.fecha", "cuantia": "p.cuantia", "cierre": "p.cierre", "entidad": "p.entidad"}
FTS_COLS = ("entidad", "objeto", "numero", "contratista")
MAX_PAGINA, MAX_OFFSET = 100, 10000

local = threading.local()
cache = {}
cache_lock = threading.Lock()


def con():
    if not hasattr(local, "con"):
        local.con = db.connect(readonly=True)
    return local.con


def cacheado(clave, ttl, fn):
    with cache_lock:
        hit = cache.get(clave)
        if hit and hit[0] > time.time():
            return hit[1]
    valor = fn()
    with cache_lock:
        cache[clave] = (time.time() + ttl, valor)
    return valor


def fts_tokens(texto):
    """Convierte texto libre en términos FTS5 seguros (prefijo, todos obligatorios)."""
    return [f'"{t}"*' for t in re.findall(r"[^\W_]+", texto.lower(), flags=re.UNICODE)[:12]]


def filtros(q):
    """Devuelve (where, params) a partir de los parámetros de consulta."""
    where, params, match = [], [], []

    def uno(nombre):
        v = q.get(nombre, [""])[0].strip()
        return v[:200] or None

    if uno("q"):
        match += fts_tokens(uno("q"))
    for col in FTS_COLS:
        if uno(col):
            toks = fts_tokens(uno(col))
            if toks:
                match.append(f"{col}:({' '.join(toks)})")
    for col in ("fuente", "modalidad", "estado", "depto", "ciudad", "tipo"):
        vals = [v for v in q.get(col, []) if v][:30]
        if vals:
            where.append(f"p.{col} IN ({','.join('?' * len(vals))})")
            params += vals
    if uno("unspsc") and re.fullmatch(r"\d{2,8}", uno("unspsc")):
        where.append("p.unspsc LIKE ?")
        params.append(uno("unspsc") + "%")
    for nombre, op in (("min", ">="), ("max", "<=")):
        try:
            if uno(nombre):
                params.append(float(uno(nombre)))
                where.append(f"p.cuantia {op} ?")
        except ValueError:
            pass
    for nombre, op in (("desde", ">="), ("hasta", "<=")):
        v = uno(nombre)
        if v and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            where.append(f"p.fecha {op} ?")
            params.append(v)
    if uno("abiertos") == "1":
        where.append("p.cierre >= ?")
        params.append(dt.date.today().isoformat())
    ids = [i for i in uno("ids").split(",") if re.fullmatch(r"S[12]:[\w.\-]+", i)][:200] if uno("ids") else []
    if ids:
        where.append(f"p.id IN ({','.join('?' * len(ids))})")
        params += ids
    if match:
        # Subconsulta para que SQLite resuelva primero el índice de texto y no lo sondee fila a fila.
        where.insert(0, "p.rowid IN (SELECT rowid FROM procesos_fts WHERE procesos_fts MATCH ?)")
        params.insert(0, " AND ".join(match))  # el AND implícito no vale tras un grupo entre paréntesis
    return (" WHERE " + " AND ".join(where)) if where else "", params


def api_procesos(q):
    where, params = filtros(q)
    try:
        size = max(1, min(MAX_PAGINA, int(q.get("size", ["30"])[0])))
        page = max(1, int(q.get("page", ["1"])[0]))
    except ValueError:
        size, page = 30, 1
    offset = min((page - 1) * size, MAX_OFFSET)
    orden = ORDEN.get(q.get("sort", ["fecha"])[0], "p.fecha")
    sentido = "ASC" if q.get("dir", ["desc"])[0] == "asc" else "DESC"
    cols = ", ".join("p." + c.strip() for c in COLUMNAS.split(","))
    c = con()
    if not where:
        total = cacheado("total", 300, lambda: c.execute("SELECT count(*) FROM procesos").fetchone()[0])
    else:
        total = c.execute(f"SELECT count(*) FROM procesos p{where}", params).fetchone()[0]
    filas = c.execute(
        f"SELECT {cols} FROM procesos p{where} "
        f"ORDER BY {orden} {sentido} NULLS LAST, p.id LIMIT ? OFFSET ?", params + [size, offset]).fetchall()
    return {"total": total, "page": page, "size": size, "data": [dict(r) for r in filas]}


def api_facetas(_q):
    def calcular():
        c, out = con(), {}
        for col in ("fuente", "modalidad", "estado", "depto", "tipo"):
            out[col] = [{"valor": r[0], "n": r[1]} for r in c.execute(
                f"SELECT {col}, count(*) n FROM procesos WHERE {col} IS NOT NULL GROUP BY {col} "
                f"ORDER BY n DESC LIMIT 80")]
        return out
    return cacheado("facetas", 900, calcular)


def api_resumen(_q):
    def calcular():
        c = con()
        ultimo = c.execute("SELECT max(fecha) FROM procesos").fetchone()[0]
        meta = {r[0]: r[1] for r in c.execute("SELECT clave, valor FROM meta")}
        return {
            "total": c.execute("SELECT count(*) FROM procesos").fetchone()[0],
            "ultimo_dia": ultimo,
            "ultimo_dia_por_fuente": {r[0]: r[1] for r in c.execute(
                "SELECT fuente, count(*) FROM procesos WHERE fecha = ? GROUP BY fuente", (ultimo,))},
            "por_dia": [{"fecha": r[0], "fuente": r[1], "n": r[2]} for r in c.execute(
                "SELECT fecha, fuente, count(*) FROM procesos WHERE fecha >= date(?, '-30 day') "
                "GROUP BY fecha, fuente ORDER BY fecha", (ultimo,))],
            "por_depto": [{"depto": r[0], "n": r[1], "cuantia": r[2]} for r in c.execute(
                "SELECT depto, count(*) n, sum(cuantia) FROM procesos WHERE depto IS NOT NULL "
                "GROUP BY depto ORDER BY n DESC LIMIT 40")],
            "ultima_sync": meta.get("ultima_sync"),
            "ventana_dias": int(meta.get("ventana_dias", 0)) or None,
        }
    return cacheado("resumen", 300, calcular)


RUTAS = {"/api/procesos": api_procesos, "/api/facetas": api_facetas, "/api/resumen": api_resumen}


class Handler(BaseHTTPRequestHandler):
    server_version = "licitaciones/1.0"
    protocol_version = "HTTP/1.1"

    def responder(self, codigo, cuerpo, tipo, cache_control="no-store"):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(cuerpo)

    def json(self, codigo, obj):
        self.responder(codigo, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        if u.path in RUTAS:
            try:
                return self.json(200, RUTAS[u.path](urllib.parse.parse_qs(u.query)))
            except Exception as e:  # una consulta mal formada no debe tumbar el hilo
                self.log_error("error en %s: %r", u.path, e)
                return self.json(500, {"error": "consulta no válida"})
        if u.path.startswith("/api/"):
            return self.json(404, {"error": "no existe"})
        rel = "index.html" if u.path in ("/", "") else u.path.lstrip("/")
        ruta = os.path.realpath(os.path.join(WEB, rel))
        if not ruta.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(ruta):
            return self.responder(404, b"No encontrado", "text/plain; charset=utf-8")
        with open(ruta, "rb") as fh:
            cuerpo = fh.read()
        tipo = mimetypes.guess_type(ruta)[0] or "application/octet-stream"
        if tipo.startswith("text/") or tipo == "application/javascript":
            tipo += "; charset=utf-8"
        self.responder(200, cuerpo, tipo, "no-cache")

    do_HEAD = do_GET

    def log_message(self, fmt, *args):
        if os.environ.get("LICITACIONES_LOG") == "1":
            super().log_message(fmt, *args)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    srv.daemon_threads = True
    print(f"Sirviendo en http://{args.host}:{args.port}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
