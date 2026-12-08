"""Aplicación web del Sistema Inteligente de Horarios ITIID (Starlette + Uvicorn)."""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import time
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import evaluar  # noqa: E402
from kit_comun import PESOS, cargar_paquete  # noqa: E402
import r1_data  # noqa: E402
import r2_cpsat  # noqa: E402
import r3_genetico  # noqa: E402
import r4_busqueda_local  # noqa: E402
import r5_llm_extractor  # noqa: E402
import r6_llm_explicador  # noqa: E402
from validador import validar  # noqa: E402

ROOT_DIR = SRC_DIR.parent
DATA_DIR = ROOT_DIR / "data"
INST_DIR = DATA_DIR / "instancias"
STATIC_DIR = SRC_DIR / "static"


async def index(request) -> HTMLResponse:
    html_path = STATIC_DIR / "index.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


async def api_instancias(request) -> JSONResponse:
    items = []
    if INST_DIR.exists():
        for p in sorted(INST_DIR.glob("*.json")):
            paq = cargar_paquete(p)
            items.append(
                {
                    "archivo": p.name,
                    "id": paq.get("id", p.stem),
                    "nombre": paq.get("nombre", p.stem),
                    "descripcion": paq.get("descripcion", ""),
                    "docentes": len(paq.get("docentes", [])),
                    "asignaturas": len(paq.get("asignaturas", [])),
                    "salones": len(paq.get("salones", [])),
                    "tiene_manual": bool(paq.get("asignaciones_manual")),
                    "tiene_previas": bool(paq.get("asignaciones")),
                    "pedido_cambio": paq.get("pedido_cambio", ""),
                }
            )
    prefs_path = DATA_DIR / "preferencias_ejemplo.json"
    prefs = cargar_paquete(prefs_path) if prefs_path.exists() else {"casos": []}
    return JSONResponse({"instancias": items, "preferencias": prefs.get("casos", [])})


async def api_cargar_instancia(request) -> JSONResponse:
    nombre = Path(request.path_params["nombre"]).name
    ruta = INST_DIR / nombre
    if not ruta.exists():
        return JSONResponse({"error": f"Instancia no encontrada: {nombre}"}, status_code=404)
    paq = cargar_paquete(ruta)
    faltantes = await run_in_threadpool(r1_data.revisar_faltantes, paq)
    vistas = await run_in_threadpool(r1_data._preparar_vistas, paq) if paq.get("asignaciones") else None
    return JSONResponse({"paquete": paq, "faltantes": faltantes, "vistas": vistas})


async def api_planeacion_real(request) -> JSONResponse:
    ruta = ROOT_DIR / "20263 PlaneaciónITIAula.xlsx"
    if not ruta.exists():
        return JSONResponse({"error": "No se encontró '20263 PlaneaciónITIAula.xlsx' en la raíz del proyecto."}, status_code=404)
    paq = await run_in_threadpool(r1_data.procesar, ruta, None)
    faltantes = await run_in_threadpool(r1_data.revisar_faltantes, paq)
    return JSONResponse({"paquete": paq, "faltantes": faltantes, "vistas": None})


async def api_plantilla_excel(request) -> Response:
    ruta = DATA_DIR / "plantilla_itiid.xlsx"
    if not ruta.exists():
        await run_in_threadpool(r1_data.exportar_plantilla_excel, ruta)
    return FileResponse(
        ruta,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename="plantilla_itiid.xlsx",
    )


async def api_importar_excel(request) -> JSONResponse:
    form = await request.form()
    archivo = form.get("archivo")
    if archivo is None:
        return JSONResponse({"error": "Falta el campo 'archivo' (.xlsx)"}, status_code=400)
    contenido = await archivo.read()
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
        tmp.write(contenido)
        tmp_path = Path(tmp.name)
    try:
        datos = await run_in_threadpool(r1_data.procesar, tmp_path, None)
        paq = {
            "version": r1_data.SCHEMA_VERSION,
            "id": datos.get("id", "EXCEL"),
            "nombre": datos.get("nombre") or getattr(archivo, "filename", "Importado desde Excel"),
            **datos,
            "asignaciones": [],
        }
        faltantes = await run_in_threadpool(r1_data.revisar_faltantes, paq)
        return JSONResponse({"paquete": paq, "faltantes": faltantes})
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        tmp_path.unlink(missing_ok=True)


def _resolver_sync(body: dict) -> dict:
    paq = copy.deepcopy(body["paquete"])
    metodo = body.get("metodo", "cpsat")
    escenario = body.get("escenario", "C")
    if escenario not in PESOS:
        escenario = "C"
    limite_seg = float(body.get("limite_seg", 10.0))
    reprogramar = bool(body.get("reprogramar", False))
    restricciones = body.get("restricciones")
    if restricciones is None:
        restricciones = paq.get("restricciones") or None
    orig_asigs = copy.deepcopy(paq.get("asignaciones")) if reprogramar and paq.get("asignaciones") else None

    t0 = time.perf_counter()
    extra: dict = {}
    if metodo == "cpsat":
        r2_cpsat.procesar(
            paq,
            escenario=escenario,
            limite_seg=limite_seg,
            reprogramar=reprogramar,
            restricciones=restricciones,
        )
    elif metodo == "genetico":
        corridas = int(body.get("corridas_ag", 10))
        _, stats = r3_genetico.optimizar_con_estadisticas(
            paq,
            escenario=escenario,
            corridas=corridas,
            limite_seg=limite_seg,
            semilla=42,
            restricciones=restricciones,
        )
        extra["stats_ag"] = stats
    elif metodo == "busqueda_local":
        r4_busqueda_local.optimizar(
            paq,
            escenario=escenario,
            limite_seg=limite_seg,
            semilla=42,
            restricciones=restricciones,
        )
    elif metodo == "manual":
        if not paq.get("asignaciones_manual"):
            raise ValueError("Esta instancia no incluye horario manual de referencia.")
        paq["asignaciones"] = copy.deepcopy(paq["asignaciones_manual"])
    elif metodo == "llm_directo":
        corrs = int(body.get("correcciones_llm", 2))
        paq, hist = r6_llm_explicador.generar_horario_llm(paq, correcciones_validador=corrs)
        extra["historial_llm"] = [
            {"ronda": h["ronda"], "modo": h["modo"], "reporte": h["reporte"], "error": h["error"]}
            for h in hist
        ]
    else:
        raise ValueError(f"Método desconocido: {metodo}")

    dt = time.perf_counter() - t0
    metricas = evaluar.evaluar_horario(
        paq,
        escenario=escenario,
        preferencias=restricciones,
        asignaciones_originales=orig_asigs,
        tiempo_seg=dt,
    )
    vistas = r1_data._preparar_vistas(paq)
    return {"paquete": paq, "metricas": metricas, "vistas": vistas, "extra": extra}


async def api_resolver(request) -> JSONResponse:
    body = await request.json()
    try:
        res = await run_in_threadpool(_resolver_sync, body)
        return JSONResponse(res)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)


async def api_comparar(request) -> JSONResponse:
    body = await request.json()
    paq = body["paquete"]
    escenario = body.get("escenario", "C")
    limite_seg = float(body.get("limite_seg", 8.0))
    incluir_llm = bool(body.get("incluir_llm", False))
    corridas_ag = int(body.get("corridas_ag", 10))
    try:
        res = await run_in_threadpool(
            evaluar.comparar_metodos_instancia,
            paq,
            escenario=escenario,
            limite_seg=limite_seg,
            incluir_llm=incluir_llm,
            corridas_ag=corridas_ag,
        )
        return JSONResponse(
            {
                "escenario": res["escenario"],
                "limite_seg": res["limite_seg"],
                "tabla_posiciones": res["tabla_posiciones"],
                "soluciones": {k: v.get("asignaciones", []) for k, v in res["soluciones"].items()},
            }
        )
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)


async def api_exportar_excel(request) -> Response:
    body = await request.json()
    paq = body["paquete"]
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        await run_in_threadpool(r1_data.exportar_excel_horarios, paq, tmp_path)
        data = tmp_path.read_bytes()
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="horario_itiid.xlsx"'},
        )
    finally:
        tmp_path.unlink(missing_ok=True)


async def api_exportar_pdf(request) -> Response:
    body = await request.json()
    paq = body["paquete"]
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        await run_in_threadpool(r1_data.exportar_pdf_horarios, paq, tmp_path)
        data = tmp_path.read_bytes()
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="horario_itiid.pdf"'},
        )
    finally:
        tmp_path.unlink(missing_ok=True)


async def api_r5_extraer(request) -> JSONResponse:
    body = await request.json()
    paq = body["paquete"]
    texto = body.get("texto", "").strip()
    if not texto:
        return JSONResponse({"error": "Ingresa texto de preferencias."}, status_code=400)
    try:
        cfg = {}
        if body.get("usar_ollama"):
            cfg = {
                "base_url": body.get("ollama_url", "http://localhost:11434/v1"),
                "modelo": body.get("ollama_modelo", "llama3.1"),
                "api_key": "ollama",
            }
        res = await run_in_threadpool(
            r5_llm_extractor.extraer_preferencias,
            texto,
            r5_llm_extractor.esquema_de(paq),
            **cfg,
        )
        return JSONResponse({"restricciones": res})
    except Exception as e:
        return JSONResponse({"error": f"Error al consultar LLM: {e}"}, status_code=502)


async def api_r5_evaluar_f1(request) -> JSONResponse:
    body = await request.json()
    paq = body["paquete"]
    casos = body.get("casos")
    if not casos:
        prefs_path = DATA_DIR / "preferencias_ejemplo.json"
        casos = cargar_paquete(prefs_path).get("casos", [])
    try:
        res = await run_in_threadpool(
            r5_llm_extractor.evaluar_extraccion,
            casos,
            r5_llm_extractor.esquema_de(paq),
        )
        return JSONResponse(res)
    except Exception as e:
        return JSONResponse({"error": f"Error al evaluar F1 con LLM: {e}"}, status_code=502)


async def api_r6_traducir(request) -> JSONResponse:
    body = await request.json()
    paq = body["paquete"]
    pedido = body.get("pedido", "").strip()
    if not pedido:
        return JSONResponse({"error": "Ingresa un pedido en español."}, status_code=400)
    try:
        fn = r6_llm_explicador.traducir_pedido_llm if body.get("usar_llm") else r6_llm_explicador.traducir_pedido
        res = await run_in_threadpool(fn, pedido, paq)
        return JSONResponse({"restricciones": res})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)


async def api_r6_explicar(request) -> JSONResponse:
    body = await request.json()
    paq = body["paquete"]
    escenario = body.get("escenario", "C")
    reporte = body.get("reporte") or await run_in_threadpool(validar, paq, PESOS.get(escenario, PESOS["C"]))
    texto = await run_in_threadpool(r6_llm_explicador.explicar, reporte, paq)
    return JSONResponse({"explicacion": texto, "reporte": reporte})


async def api_r6_editar(request) -> JSONResponse:
    body = await request.json()
    paq = body["paquete"]
    pedido = body.get("pedido", "").strip()
    if not pedido:
        return JSONResponse({"error": "Ingresa qué quieres editar."}, status_code=400)
    try:
        res = await run_in_threadpool(r6_llm_explicador.editar_con_llm, pedido, paq)
    except Exception as e:
        return JSONResponse({"error": f"Error al consultar el LLM: {e}"}, status_code=502)
    if res["aplicada"]:
        res["metricas"] = await run_in_threadpool(evaluar.evaluar_horario, res["paquete"])
        res["vistas"] = await run_in_threadpool(r1_data._preparar_vistas, res["paquete"])
    return JSONResponse(res)


routes = [
    Route("/", index, methods=["GET"]),
    Route("/api/instancias", api_instancias, methods=["GET"]),
    Route("/api/instancia/{nombre}", api_cargar_instancia, methods=["GET"]),
    Route("/api/planeacion-real", api_planeacion_real, methods=["GET"]),
    Route("/api/plantilla-excel", api_plantilla_excel, methods=["GET"]),
    Route("/api/importar-excel", api_importar_excel, methods=["POST"]),
    Route("/api/resolver", api_resolver, methods=["POST"]),
    Route("/api/comparar", api_comparar, methods=["POST"]),
    Route("/api/exportar/excel", api_exportar_excel, methods=["POST"]),
    Route("/api/exportar/pdf", api_exportar_pdf, methods=["POST"]),
    Route("/api/r5/extraer", api_r5_extraer, methods=["POST"]),
    Route("/api/r5/evaluar-f1", api_r5_evaluar_f1, methods=["POST"]),
    Route("/api/r6/traducir", api_r6_traducir, methods=["POST"]),
    Route("/api/r6/editar", api_r6_editar, methods=["POST"]),
    Route("/api/r6/explicar", api_r6_explicar, methods=["POST"]),
]

app = Starlette(debug=False, routes=routes)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
