"""Tests: normalisation of SECOP rows, search filters and the HTTP API, on a temporary database.

Run from the project root:  python3 -m unittest discover -s tests
"""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

TMP = tempfile.mkdtemp(prefix="licitaciones-test-")
os.environ["LICITACIONES_DB"] = os.path.join(TMP, "test.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db  # noqa: E402
import ingest  # noqa: E402
import server  # noqa: E402

S2 = {
    "id_del_proceso": "CO1.REQ.1001", "entidad": "ALCALDIA DE MEDELLIN", "nit_entidad": "890905211",
    "departamento_entidad": "Antioquia", "ciudad_entidad": "Medellín",
    "referencia_del_proceso": "SA-001-2026", "nombre_del_procedimiento": "Mantenimiento de parques",
    "descripci_n_del_procedimiento": "Mantenimiento preventivo de parques y zonas verdes",
    "precio_base": "150000000", "modalidad_de_contratacion": "Selección abreviada",
    "estado_resumen": "Presentación de oferta", "tipo_de_contrato": "Servicios",
    "codigo_principal_de_categoria": "V1.70111700", "fecha_de_publicacion_del": "2026-11-20T00:00:00.000",
    "fecha_de_recepcion_de": "2099-12-01T00:00:00.000", "nombre_del_proveedor": "No Definido",
    "valor_total_adjudicacion": "0", "urlproceso": {"url": "https://community.secop.gov.co/x"},
}
S1 = {
    "uid": "26-1-2002-1", "nombre_entidad": "GOBERNACION DEL VALLE", "departamento_entidad": "Valle del Cauca",
    "municipio_entidad": "Cali", "numero_de_proceso": "MC-77", "objeto_a_contratar": "Suministro de papelería",
    "cuantia_proceso": "8500000", "modalidad_de_contratacion": "Mínima cuantía",
    "estado_del_proceso": "Celebrado", "tipo_de_contrato": "Suministro", "id_clase": "44121600",
    "nombre_clase": "Suministros de escritorio", "fecha_de_cargue_en_el_secop": "2026-11-18",
    "nom_razon_social_contratista": "PAPELERIA EL CENTRO SAS", "cuantia_contrato": "8400000",
    "ruta_proceso_en_secop_i": "https://www.contratos.gov.co/y", "ultima_actualizacion": "2026-11-19",
}


class Normalisation(unittest.TestCase):
    def test_nulls(self):
        for v in (None, "", "  ", "No Definido", "NO APLICA", "Sin adjudicar"):
            self.assertIsNone(ingest.limpio(v))
        self.assertEqual(ingest.limpio("  Cali "), "Cali")

    def test_numbers(self):
        self.assertEqual(ingest.numero("1500.5"), 1500.5)
        for v in ("0", "-3", "abc", None):
            self.assertIsNone(ingest.numero(v))

    def test_s2_row(self):
        r = ingest.fila_s2(S2)
        self.assertEqual(r[0], "S2:CO1.REQ.1001")
        self.assertEqual(r[13], "70111700", "UNSPSC loses its V1. prefix")
        self.assertEqual(r[15], "2026-11-20")
        self.assertIsNone(r[17], "'No Definido' supplier is empty")
        self.assertIsNone(r[18], "zero award is empty")
        self.assertEqual(r[19], "https://community.secop.gov.co/x")
        self.assertEqual(len(r), 21)

    def test_s1_row(self):
        r = ingest.fila_s1(S1)
        self.assertEqual((r[0], r[1], r[13], r[14]), ("S1:26-1-2002-1", "S1", "44121600", "Suministros de escritorio"))
        self.assertEqual(r[8], "Suministro de papelería", "objeto falls back to the title")


class Search(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        c = db.connect()
        c.execute(ingest.UPSERT, ingest.fila_s2(S2))
        c.execute(ingest.UPSERT, ingest.fila_s1(S1))
        c.execute("INSERT OR REPLACE INTO meta VALUES ('ultima_sync', '2026-11-20T06:15:00')")
        c.commit()
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return r.status, r.headers, r.read()

    def test_fts_tokens_are_quoted(self):
        self.assertEqual(server.fts_tokens('parques "OR" x*'), ['"parques"*', '"or"*', '"x"*'])

    def test_free_text_ignores_accents(self):
        d = server.api_procesos({"q": ["papeleria"]})
        self.assertEqual([x["id"] for x in d["data"]], ["S1:26-1-2002-1"])

    def test_filters(self):
        self.assertEqual(server.api_procesos({"depto": ["Antioquia"]})["total"], 1)
        self.assertEqual(server.api_procesos({"min": ["100000000"]})["total"], 1)
        self.assertEqual(server.api_procesos({"unspsc": ["4412"]})["data"][0]["fuente"], "S1")
        self.assertEqual(server.api_procesos({"abiertos": ["1"]})["data"][0]["id"], "S2:CO1.REQ.1001")
        self.assertEqual(server.api_procesos({"unspsc": ["44'; DROP"]})["total"], 2, "bad UNSPSC is ignored")

    def test_sort_and_paging(self):
        d = server.api_procesos({"sort": ["cuantia"], "dir": ["asc"], "size": ["1"]})
        self.assertEqual((d["total"], len(d["data"]), d["data"][0]["fuente"]), (2, 1, "S1"))

    def test_http_api(self):
        status, headers, body = self.get("/api/procesos?q=parques")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["total"], 1)
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual(json.loads(self.get("/api/resumen")[2])["total"], 2)

    def test_static_and_traversal(self):
        self.assertEqual(self.get("/")[0], 200)
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.get("/../db.py")
        self.assertEqual(e.exception.code, 404)

    def test_read_only(self):
        req = urllib.request.Request(self.base + "/api/procesos", data=b"{}", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        self.assertEqual(e.exception.code, 501)


if __name__ == "__main__":
    unittest.main()
