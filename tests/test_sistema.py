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
    assert not any(a["docente"] == "ROBERTO" and a["dia"] == 3 for a in nuevo)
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
    rest = r6_llm_explicador.traducir_pedido("El docente ROBERTO no puede los miércoles", paq_i2)
    assert rest == [{"tipo": "no_disponible", "docente": "ROBERTO", "dias": [3], "inicio": "00:00", "fin": "24:00"}]

    # Simular respuesta inválida del LLM en ronda 0 y ronda 1 (como en P1)
    aid0 = paq_i2["asignaturas"][0]["id"]
    sid0 = paq_i2["salones"][0]["id"]
    mal_json = json.dumps({"asignaciones": [{"asignatura": aid0, "docente": "ROBERTO", "salon": sid0, "dia": 1, "inicio": "07:00"}]})
    monkeypatch.setattr(r6_llm_explicador, "llamar_llm", lambda *args, **kwargs: mal_json)
    _, hist = r6_llm_explicador.generar_horario_llm(paq_i2, correcciones_validador=1)
    assert len(hist) == 2
    assert hist[0]["modo"] == "sin_correcciones"
    assert not hist[0]["reporte"]["valido"]
    assert len(hist[0]["reporte"]["violaciones_duras"]) > 0


# ------------------------------------------------------------------ R6-d Edición LLM
def _mover_sin_violar(paq: dict, ses: dict) -> tuple[int, str]:
    """Primer (dia, inicio) al que se puede mover 'ses' sin violaciones duras."""
    otras = [a for a in paq["asignaciones"] if a is not ses]
    for dia in range(1, 8):
        for hora in range(7, 18):
            inicio = f"{hora:02d}:00"
            rep = validador.validar(
                {**paq, "asignaciones": otras + [dict(ses, dia=dia, inicio=inicio)]}
            )
            if not rep["violaciones_duras"]:
                return dia, inicio
    raise AssertionError("no hay slot libre para mover la sesión")


def test_r6d_parsear_y_aplicar_edicion_valida(paq_i2: dict):
    paq = copy.deepcopy(paq_i2)
    paq["asignaciones"] = r2_cpsat.resolver(paq, limite_seg=5.0)
    ses = paq["asignaciones"][0]
    dia_ok, inicio_ok = _mover_sin_violar(paq, ses)
    crudo = json.dumps({"editar": [{
        "asignatura": ses["asignatura"], "docente": ses["docente"], "salon": ses["salon"],
        "dia": ses["dia"], "inicio": ses["inicio"],
        "cambios": {"dia": dia_ok, "inicio": inicio_ok},
    }]})
    ediciones = r6_llm_explicador._parsear_ediciones(crudo)
    assert len(ediciones) == 1
    nuevo, cambios = r6_llm_explicador.aplicar_ediciones(paq, ediciones)
    assert len(cambios) == 1
    # el paquete de entrada queda intacto (copia profunda)
    assert paq["asignaciones"][0] == ses
    assert nuevo["asignaciones"][0] is not ses
    assert validador.validar(nuevo)["violaciones_duras"] == []


def test_r6d_edicion_con_cruce_se_rechaza(paq_i2: dict):
    paq = copy.deepcopy(paq_i2)
    paq["asignaciones"] = r2_cpsat.resolver(paq, limite_seg=5.0)
    por_docente: dict[str, list[dict]] = {}
    for a in paq["asignaciones"]:
        por_docente.setdefault(a["docente"], []).append(a)
    par = next(v for v in por_docente.values() if len(v) >= 2)
    s, otra = par[0], par[1]
    if s["dia"] == otra["dia"] and s["inicio"] == otra["inicio"]:
        pytest.skip("el solver produjo un solape improbable")
    ediciones = [{
        "asignatura": s["asignatura"], "docente": s["docente"], "salon": s["salon"],
        "dia": s["dia"], "inicio": s["inicio"],
        "cambios": {"dia": otra["dia"], "inicio": otra["inicio"]},
    }]
    nuevo, _ = r6_llm_explicador.aplicar_ediciones(paq, ediciones)
    rep = validador.validar(nuevo)
    assert not rep["valido"] and rep["violaciones_duras"]


def test_r6d_parsear_basura_devuelve_vacio():
    assert r6_llm_explicador._parsear_ediciones("no soy json") == []
    assert r6_llm_explicador._parsear_ediciones("") == []
    assert r6_llm_explicador._parsear_ediciones(json.dumps({"editar": [{"foo": 1}]})) == []
    assert r6_llm_explicador._parsear_ediciones(json.dumps({"editar": []})) == []


def test_r6d_editar_con_llm_ok_y_api_caida(paq_i2: dict, monkeypatch):
    paq = copy.deepcopy(paq_i2)
    paq["asignaciones"] = r2_cpsat.resolver(paq, limite_seg=5.0)
    ses = paq["asignaciones"][0]
    dia_ok, inicio_ok = _mover_sin_violar(paq, ses)
    salida = json.dumps({"editar": [{
        "asignatura": ses["asignatura"], "docente": ses["docente"], "salon": ses["salon"],
        "dia": ses["dia"], "inicio": ses["inicio"],
        "cambios": {"dia": dia_ok, "inicio": inicio_ok}}]})
    monkeypatch.setattr(r6_llm_explicador, "llamar_llm", lambda *a, **k: salida)
    res = r6_llm_explicador.editar_con_llm("mueve esa clase a otro día", paq)
    assert res["aplicada"] is True
    assert res["reporte"]["valido"] is True
    assert len(res["cambios"]) == 1
    assert paq["asignaciones"][0] == ses  # entrada intacta

    def _boom(*a, **k):
        raise RuntimeError("api caida")
    monkeypatch.setattr(r6_llm_explicador, "llamar_llm", _boom)
    with pytest.raises(RuntimeError):
        r6_llm_explicador.editar_con_llm("mueve algo", paq)


# ------------------------------------------------------------------ R6-d Edición LLM (endpoint)
def test_r6d_endpoint_editar_valida_pedido(paq_i2: dict):
    client = TestClient(web_app.app)
    r = client.post("/api/r6/editar", json={"paquete": paq_i2, "pedido": ""})
    assert r.status_code == 400


# ------------------------------------------------------------------ Web App
def test_web_app_flujo_completo(paq_i2: dict):
    client = TestClient(web_app.app)

    r_idx = client.get("/")
    assert r_idx.status_code == 200
    assert "ITIID" in r_idx.text

    r_list = client.get("/api/instancias")
    assert r_list.status_code == 200
    insts = {i["id"]: i for i in r_list.json()["instancias"]}
    assert {"I1", "I2", "I3", "I4", "I5"}.issubset(insts)
    assert insts["I2"]["tiene_manual"] is True
    assert insts["I5"]["tiene_manual"] is True

    r_real = client.get("/api/planeacion-real")
    assert r_real.status_code == 200
    paq_real = r_real.json()["paquete"]
    assert len(paq_real["asignaciones_manual"]) == 299
    assert r_real.json()["faltantes"] == []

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

    excel_real = ROOT / "20263 PlaneaciónITIAula.xlsx"
    if excel_real.exists():
        r_imp_real = client.post(
            "/api/importar-excel",
            files={"archivo": (excel_real.name, excel_real.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert r_imp_real.status_code == 200
        assert len(r_imp_real.json()["paquete"]["asignaciones_manual"]) == 299

    # Validar carga directa de referencia manual
    r_man = client.post("/api/resolver", json={"paquete": paq_i2, "metodo": "manual", "escenario": "C"})
    assert r_man.status_code == 200
    assert r_man.json()["metricas"]["valido"] is True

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
    metodos_cmp = {m["metodo"] for m in r_cmp.json()["tabla_posiciones"]}
    assert "Horario Manual (Ref.)" in metodos_cmp
    assert len(r_cmp.json()["tabla_posiciones"]) >= 4

    r_trad = client.post("/api/r6/traducir", json={"paquete": paq_i2, "pedido": "El docente ROBERTO no puede los miércoles"})
    assert r_trad.status_code == 200
    assert r_trad.json()["restricciones"][0]["docente"] == "ROBERTO"
