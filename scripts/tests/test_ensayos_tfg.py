"""Pruebas sin red de los criterios de acierto y de entrega del TFG."""
import hashlib
import io
import json
import sys
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).parents[1] / "tfg"), *sys.path]):
    from medir_descargas import verificar
    from resumir_ensayos import busqueda


class EnsayosTest(unittest.TestCase):
    def test_separa_ausencia_de_fallos_y_calcula_el_rango_sobre_todas_las_consultas_con_respuesta(self):
        tipos = ["nombre"] * 10 + ["tarea"] * 20 + ["sinónimos"] * 10 + ["ambigua"] * 4 + ["sin_respuesta"] * 6
        consultas = [dict(id=str(i), tipo=t, idioma="en" if 20 <= i < 30 else "es", consulta=str(i),
                          pertinentes=["a", "b"] if i < 44 else []) for i, t in enumerate(tipos)]
        plan = dict(consultas=consultas, revision="r", filtros={}, bilingue=True, fijadoUTC="1")
        estado = dict(indice=dict(complete=True, expected=5, indexed=5), catalogo={"all": 5})
        filas = []
        for i in range(50):
            for modo in ("lexical", "semantic"):
                pagina = ["x", "a"] if i in (0, 44) else []
                fila = dict(id=str(i), solicitado=modo, ms=1)
                if i in (1, 45):
                    fila["error"] = "TimeoutError"
                else:
                    fila.update(http=200, aplicado="lexical", total=len(pagina), cincoPrimeros=pagina,
                                posicion=2 if i == 0 else None)
                filas.append(fila)
        datos = dict(revision="r", filtros={}, inicioUTC="2", antes=estado, despues=estado, resultados=filas)
        with patch("resumir_ensayos.leer", side_effect=[plan, datos]):
            resultado = busqueda(Path("."))
        total = resultado["total"]["semantic"]
        self.assertEqual((total["consultas"], total["top1"], total["top3"], total["aciertos"]), (44, 0, 1, 1))
        self.assertAlmostEqual(total["mrr5"], .5 / 44)
        self.assertEqual(len(total["respaldoLiteral"]), 43)
        sin = resultado["sin_respuesta"]["semantic"]
        self.assertEqual((sin["falsosPositivos"], sin["errores"], len(sin["sinResultados"])), (["44"], ["45"], 4))

    def test_rechaza_formato_ajeno_y_huella_incorrecta(self):
        huella = hashlib.sha256(b"test").hexdigest()
        dato = dict(appId="a", itemId="i", sourceRef="r", status="COMPLETED", archivePath="a.dmg",
                    filename="a.dmg", sizeBytes=4, sha256=huella)
        archivo = io.BytesIO()
        with zipfile.ZipFile(archivo, "w") as z:
            z.writestr("a.dmg", b"test")
            z.writestr("manifest.json", json.dumps(dict(manifestVersion=3, jobId="t", status="READY",
                                                         items=[dato])))
        trabajo = dict(id="t", status="READY", acceptedCount=1, items=[dict(dato, id="i")],
                       artifactSizeBytes=archivo.tell(), artifactSha256=hashlib.sha256(archivo.getvalue()).hexdigest())
        item = dict(appId="a", sourceRef="r", sistema="macos")
        verificar(archivo, trabajo, [item])
        self.assertTrue(item["verificado"])
        with self.assertRaisesRegex(ValueError, "entrada_invalida"):
            verificar(archivo, trabajo, [dict(item, sistema="windows")])
        trabajo["artifactSha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "zip_distinto"):
            verificar(archivo, trabajo, [item])
