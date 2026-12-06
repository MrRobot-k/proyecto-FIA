"""Pruebas de integración del sistema completo (R1–R6, evaluación y app web)."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import openpyxl
import pytest
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import evaluar  # noqa: E402
from kit_comun import candidatos, cargar_paquete  # noqa: E402
import r1_data  # noqa: E402
import r2_cpsat  # noqa: E402
import r3_genetico  # noqa: E402
import r4_busqueda_local  # noqa: E402
import r5_llm_extractor  # noqa: E402
import r6_llm_explicador  # noqa: E402
import validador  # noqa: E402
import web_app  # noqa: E402


@pytest.fixture
def paq_i2() -> dict:
    return cargar_paquete(ROOT / "data" / "instancias" / "I2_itiid_cuatrimestre.json")


@pytest.fixture
def paq_i4() -> dict:
    return cargar_paquete(ROOT / "data" / "instancias" / "I4_cambio.json")


# ------------------------------------------------------------------ R1 Export
def test_r1_exportar_excel_y_pdf(paq_i2: dict, tmp_path: Path):
    paq = copy.deepcopy(paq_i2)
    paq["asignaciones"] = r2_cpsat.resolver(paq, limite_seg=5.0)
    xlsx = r1_data.exportar_excel_horarios(paq, tmp_path / "horarios.xlsx")
    pdf = r1_data.exportar_pdf_horarios(paq, tmp_path / "horarios.pdf")

    assert xlsx.exists() and xlsx.stat().st_size > 1000
    wb = openpyxl.load_workbook(xlsx)
    assert set(["Sabana_General_ITIID", "Por_Docente", "Por_Grupo", "Por_Aula"]).issubset(wb.sheetnames)

    assert pdf.exists() and pdf.read_bytes()[:4] == b"%PDF"


# ------------------------------------------------------------------ R2 CP-SAT
def test_r2_escenarios_y_reprogramacion_i4(paq_i2: dict, paq_i4: dict):
    for esc in ("A", "B", "C"):
        asigs = r2_cpsat.resolver(copy.deepcopy(paq_i2), escenario=esc, limite_seg=5.0)
        rep = validador.validar({**paq_i2, "asignaciones": asigs})
        assert rep["valido"], f"Escenario {esc} inválido: {rep}"

    orig = copy.deepcopy(paq_i4["asignaciones"])
    nuevo = r2_cpsat.resolver(copy.deepcopy(paq_i4), reprogramar=True, restricciones=paq_i4["restricciones"], limite_seg=5.0)
    rep_i4 = validador.validar({**paq_i4, "asignaciones": nuevo})
    assert rep_i4["valido"]
    assert not any(a["docente"] == "D01" and a["dia"] == 3 for a in nuevo)
    movidas, conservadas = evaluar.sesiones_movidas(orig, nuevo)
    assert conservadas > 0
    assert movidas < len(orig)


# ------------------------------------------------------------------ R3 & R4
def test_r3_genetico_10_corridas(paq_i2: dict):
    paq, stats = r3_genetico.optimizar_con_estadisticas(
        copy.deepcopy(paq_i2), corridas=10, poblacion=30, generaciones=50, limite_seg=5.0, semilla=123
    )
    rep = validador.validar(paq)
    assert rep["valido"]
    assert stats["corridas_validas"] >= 1


def test_r4_backtracking_y_reparacion(paq_i2: dict):
    import random

    dom = candidatos(paq_i2)
    cohortes = {a["id"]: a["grupo"] for a in paq_i2["asignaturas"]}
    sol_bt = r4_busqueda_local.backtracking_mrv(paq_i2, dom, random.Random(42), cohortes=cohortes)
    assert sol_bt is not None
    paq_bt = {**paq_i2, "asignaciones": list(sol_bt.values())}
    assert validador.validar(paq_bt)["valido"]

    paq_hc = r4_busqueda_local.optimizar(copy.deepcopy(paq_i2), limite_seg=4.0, semilla=42)
    assert validador.validar(paq_hc)["valido"]


# ------------------------------------------------------------------ R5 & R6
def test_r5_metricas_por_tipo_y_evaluacion(monkeypatch):
    pred = [
        {"tipo": "no_disponible", "docente": "D01", "dias": [3], "inicio": "00:00", "fin": "24:00"},
        {"tipo": "prefiere", "docente": "D02", "dias": [1], "inicio": "07:00", "fin": "09:00"},
    ]
    ref = [
        {"tipo": "no_disponible", "docente": "D01", "dias": [3], "inicio": "00:00", "fin": "24:00"},
        {"tipo": "prefiere", "docente": "D02", "dias": [1, 2], "inicio": "07:00", "fin": "11:00"},
    ]
    m = r5_llm_extractor.metricas_por_tipo(pred, ref)
    assert m["no_disponible"]["f1"] == 1.0
    assert m["prefiere"]["f1"] == 0.0
    assert m["global"]["f1"] == 0.5

    respuestas = iter(
        [
            json.dumps({"restricciones": [{"tipo": "no_disponible", "docente": "D01", "dias": [3], "inicio": "00:00", "fin": "24:00"}]}),
            json.dumps({"restricciones": [{"tipo": "prefiere", "docente": "D02", "dias": [1], "inicio": "07:00", "fin": "11:00"}]}),
        ]
    )
    monkeypatch.setattr(r5_llm_extractor, "llamar_llm", lambda *args, **kwargs: next(respuestas))
    casos = [
        {"id": "1", "texto": "D01 no puede miercoles", "referencia": [ref[0]]},
        {"id": "2", "texto": "D02 prefiere lunes", "referencia": [ref[1]]},
    ]
    ev = r5_llm_extractor.evaluar_extraccion(casos, {"docentes": [], "salones": [], "asignaturas": []})
    assert ev["metricas"]["no_disponible"]["f1"] == 1.0
    assert ev["metricas"]["global"]["tp"] == 1


def test_r6_directo_y_traductor(paq_i2: dict, monkeypatch):
    rest = r6_llm_explicador.traducir_pedido("El docente D01 no puede los miércoles", paq_i2)
    assert rest == [{"tipo": "no_disponible", "docente": "D01", "dias": [3], "inicio": "00:00", "fin": "24:00"}]

    # Simular respuesta inválida del LLM en ronda 0 y ronda 1 (como en P1)
    mal_json = json.dumps({"asignaciones": [{"asignatura": "FIA-701", "docente": "D01", "salon": "A-101", "dia": 1, "inicio": "07:00"}]})
    monkeypatch.setattr(r6_llm_explicador, "llamar_llm", lambda *args, **kwargs: mal_json)
    _, hist = r6_llm_explicador.generar_horario_llm(paq_i2, correcciones_validador=1)
    assert len(hist) == 2
    assert hist[0]["modo"] == "sin_correcciones"
    assert not hist[0]["reporte"]["valido"]
    assert len(hist[0]["reporte"]["violaciones_duras"]) > 0


# ------------------------------------------------------------------ Web App
def test_web_app_flujo_completo(paq_i2: dict):
    client = TestClient(web_app.app)

    r_idx = client.get("/")
    assert r_idx.status_code == 200
    assert "ITIID" in r_idx.text

    r_list = client.get("/api/instancias")
    assert r_list.status_code == 200
    ids = {i["id"] for i in r_list.json()["instancias"]}
    assert {"I1", "I2", "I3", "I4"}.issubset(ids)

    r_i2 = client.get("/api/instancia/I2_itiid_cuatrimestre.json")
    assert r_i2.status_code == 200
    assert r_i2.json()["faltantes"] == []

    r_tpl = client.get("/api/plantilla-excel")
    assert r_tpl.status_code == 200
    assert len(r_tpl.content) > 1000

    r_imp = client.post(
        "/api/importar-excel",
        files={"archivo": ("plantilla.xlsx", r_tpl.content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r_imp.status_code == 200
    assert len(r_imp.json()["paquete"]["asignaturas"]) == len(paq_i2["asignaturas"])

    r_res = client.post("/api/resolver", json={"paquete": paq_i2, "metodo": "cpsat", "escenario": "C", "limite_seg": 5})
    assert r_res.status_code == 200
    res_data = r_res.json()
    assert res_data["metricas"]["valido"] is True

    paq_res = res_data["paquete"]
    r_xlsx = client.post("/api/exportar/excel", json={"paquete": paq_res})
    assert r_xlsx.status_code == 200
    assert len(r_xlsx.content) > 1000

    r_pdf = client.post("/api/exportar/pdf", json={"paquete": paq_res})
    assert r_pdf.status_code == 200
    assert r_pdf.content[:4] == b"%PDF"

    r_cmp = client.post("/api/comparar", json={"paquete": paq_i2, "escenario": "C", "limite_seg": 3})
    assert r_cmp.status_code == 200
    assert len(r_cmp.json()["tabla_posiciones"]) >= 3

    r_trad = client.post("/api/r6/traducir", json={"paquete": paq_i2, "pedido": "El docente D01 no puede los miércoles"})
    assert r_trad.status_code == 200
    assert r_trad.json()["restricciones"][0]["docente"] == "D01"
