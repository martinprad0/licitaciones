#!/usr/bin/env python3
"""Sincroniza procesos de SECOP I y SECOP II desde datos.gov.co hacia SQLite.

Uso:
    python3 ingest.py                 # incremental (o carga inicial de 90 días)
    python3 ingest.py --dias 365      # ventana de la carga inicial / de la purga
    python3 ingest.py --completo      # vuelve a traer toda la ventana
"""
import argparse
import datetime as dt
import json
import sys
import time
import urllib.parse
import urllib.request

import db

BASE = "https://www.datos.gov.co/resource/{}.json"
PAGINA = 20000
NULOS = {"", "no definido", "no adjudicado", "sin adjudicar", "unspecified", "no aplica"}


def limpio(v):
    if v is None:
        return None
    v = str(v).strip()
    return None if v.lower() in NULOS else v


def numero(v):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def dia(v):
    return v[:10] if v else None


def enlace(v):
    return v.get("url") if isinstance(v, dict) else limpio(v)


def fila_s2(r):
    unspsc = limpio(r.get("codigo_principal_de_categoria"))
    if unspsc and unspsc.upper().startswith("V1."):
        unspsc = unspsc[3:]
    return (
        "S2:" + r["id_del_proceso"], "S2",
        limpio(r.get("entidad")), limpio(r.get("nit_entidad")),
        limpio(r.get("departamento_entidad")), limpio(r.get("ciudad_entidad")),
        limpio(r.get("referencia_del_proceso")),
        limpio(r.get("nombre_del_procedimiento")),
        limpio(r.get("descripci_n_del_procedimiento")) or limpio(r.get("nombre_del_procedimiento")),
        numero(r.get("precio_base")),
        limpio(r.get("modalidad_de_contratacion")),
        limpio(r.get("estado_resumen")) or limpio(r.get("estado_del_procedimiento")),
        limpio(r.get("tipo_de_contrato")),
        unspsc, None,
        dia(r.get("fecha_de_publicacion_del") or r.get("fecha_de_ultima_publicaci")),
        dia(r.get("fecha_de_recepcion_de")),
        limpio(r.get("nombre_del_proveedor")),
        numero(r.get("valor_total_adjudicacion")),
        enlace(r.get("urlproceso")),
        dia(r.get("fecha_de_ultima_publicaci")),
    )


def fila_s1(r):
    return (
        "S1:" + r["uid"], "S1",
        limpio(r.get("nombre_entidad")), limpio(r.get("nit_de_la_entidad")),
        limpio(r.get("departamento_entidad")), limpio(r.get("municipio_entidad")),
        limpio(r.get("numero_de_proceso")),
        limpio(r.get("objeto_a_contratar")),
        limpio(r.get("detalle_del_objeto_a_contratar")) or limpio(r.get("objeto_a_contratar")),
        numero(r.get("cuantia_proceso")),
        limpio(r.get("modalidad_de_contratacion")),
        limpio(r.get("estado_del_proceso")),
        limpio(r.get("tipo_de_contrato")),
        limpio(r.get("id_clase")), limpio(r.get("nombre_clase")),
        dia(r.get("fecha_de_cargue_en_el_secop")),
        None,
        limpio(r.get("nom_razon_social_contratista")),
        numero(r.get("cuantia_contrato")),
        enlace(r.get("ruta_proceso_en_secop_i")),
        dia(r.get("ultima_actualizacion")),
    )


FUENTES = {
    "S2": {
        "dataset": "p6dx-8zbt",
        "clave": "id_del_proceso",
        "publicado": "fecha_de_publicacion_del",
        "actualizado": "fecha_de_ultima_publicaci",
        "campos": "id_del_proceso,entidad,nit_entidad,departamento_entidad,ciudad_entidad,"
                  "referencia_del_proceso,nombre_del_procedimiento,descripci_n_del_procedimiento,"
                  "precio_base,modalidad_de_contratacion,estado_resumen,estado_del_procedimiento,"
                  "tipo_de_contrato,codigo_principal_de_categoria,fecha_de_publicacion_del,"
                  "fecha_de_ultima_publicaci,fecha_de_recepcion_de,nombre_del_proveedor,"
                  "valor_total_adjudicacion,urlproceso",
        "fila": fila_s2,
    },
    "S1": {
        "dataset": "f789-7hwg",
        "clave": "uid",
        "publicado": "fecha_de_cargue_en_el_secop",
        "actualizado": "ultima_actualizacion",
        "campos": "uid,nombre_entidad,nit_de_la_entidad,departamento_entidad,municipio_entidad,"
                  "numero_de_proceso,objeto_a_contratar,detalle_del_objeto_a_contratar,cuantia_proceso,"
                  "modalidad_de_contratacion,estado_del_proceso,tipo_de_contrato,id_clase,nombre_clase,"
                  "fecha_de_cargue_en_el_secop,nom_razon_social_contratista,cuantia_contrato,"
                  "ruta_proceso_en_secop_i,ultima_actualizacion",
        "fila": fila_s1,
    },
}

UPSERT = """
INSERT INTO procesos (id, fuente, entidad, nit, depto, ciudad, numero, titulo, objeto, cuantia, modalidad,
                      estado, tipo, unspsc, unspsc_nombre, fecha, cierre, contratista, valor_adjudicado, url,
                      actualizado)
VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
ON CONFLICT(id) DO UPDATE SET
    entidad=excluded.entidad, nit=excluded.nit, depto=excluded.depto, ciudad=excluded.ciudad,
    numero=excluded.numero, titulo=excluded.titulo, objeto=excluded.objeto, cuantia=excluded.cuantia,
    modalidad=excluded.modalidad, estado=excluded.estado, tipo=excluded.tipo, unspsc=excluded.unspsc,
    unspsc_nombre=excluded.unspsc_nombre, fecha=excluded.fecha, cierre=excluded.cierre,
    contratista=excluded.contratista, valor_adjudicado=excluded.valor_adjudicado, url=excluded.url,
    actualizado=excluded.actualizado
"""


def pedir(dataset, params):
    url = BASE.format(dataset) + "?" + urllib.parse.urlencode(params)
    for intento in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "licitaciones-figaro/1.0"})
            with urllib.request.urlopen(req, timeout=180) as resp:
                return json.load(resp)
        except Exception as e:  # red inestable o límite de peticiones: reintentar con espera
            if intento == 3:
                raise
            print(f"  reintento {intento + 1}: {e}", file=sys.stderr)
            time.sleep(10 * (intento + 1))


def sincronizar(con, nombre, ventana, completo):
    f = FUENTES[nombre]
    ultimo = None if completo else con.execute(
        "SELECT valor FROM meta WHERE clave=?", (f"sync_{nombre}",)).fetchone()
    where = f"{f['publicado']} >= '{ventana}T00:00:00'"
    if ultimo:
        # dos días de solape por si el portal publica con retraso
        desde = (dt.date.fromisoformat(ultimo["valor"]) - dt.timedelta(days=2)).isoformat()
        where += f" AND {f['actualizado']} >= '{desde}T00:00:00'"
    total, offset, inicio = 0, 0, dt.date.today().isoformat()
    while True:
        filas = pedir(f["dataset"], {
            "$select": f["campos"], "$where": where, "$order": ":id",
            "$limit": PAGINA, "$offset": offset,
        })
        if not filas:
            break
        with con:
            con.executemany(UPSERT, [f["fila"](r) for r in filas if r.get(f["clave"])])
        total += len(filas)
        offset += len(filas)
        print(f"  {nombre}: {total} filas", flush=True)
        if len(filas) < PAGINA:
            break
    with con:
        con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (f"sync_{nombre}", inicio))
    return total


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dias", type=int, default=90, help="ventana de publicación a conservar (por defecto 90)")
    ap.add_argument("--completo", action="store_true", help="ignora la última sincronización")
    ap.add_argument("--fuente", choices=sorted(FUENTES), action="append", help="solo esta fuente")
    args = ap.parse_args()

    ventana = (dt.date.today() - dt.timedelta(days=args.dias)).isoformat()
    con = db.connect()
    for nombre in args.fuente or sorted(FUENTES):
        print(f"Sincronizando {nombre} desde {ventana}…", flush=True)
        n = sincronizar(con, nombre, ventana, args.completo)
        print(f"  {nombre}: listo, {n} filas recibidas")
    with con:
        borradas = con.execute("DELETE FROM procesos WHERE fecha < ?", (ventana,)).rowcount
        con.execute("INSERT OR REPLACE INTO meta VALUES ('ultima_sync', ?)",
                    (dt.datetime.now().isoformat(timespec="seconds"),))
        con.execute("INSERT OR REPLACE INTO meta VALUES ('ventana_dias', ?)", (str(args.dias),))
    con.execute("INSERT INTO procesos_fts(procesos_fts) VALUES ('optimize')")
    con.commit()
    total = con.execute("SELECT count(*) FROM procesos").fetchone()[0]
    print(f"Purgadas {borradas} filas fuera de la ventana. Total en la base: {total}")


if __name__ == "__main__":
    main()
