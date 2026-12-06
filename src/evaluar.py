"""Pipeline de evaluación, métricas detalladas y tabla de posiciones (Kit Común)."""
from __future__ import annotations

import argparse
import copy
import json
import time
from pathlib import Path

from kit_comun import PESOS, cargar_paquete, guardar_paquete
from validador import _huecos, validar


def clasificar_violaciones(violaciones: list[str]) -> dict[str, int]:
    """Desglosa las violaciones duras por tipo según los mensajes del validador oficial."""
    conteo = {
        "docente": 0,
        "salon": 0,
        "grupo": 0,
        "disponibilidad": 0,
        "horas_no_cubiertas": 0,
        "docente_no_autorizado": 0,
        "formato_o_id": 0,
    }
    for v in violaciones:
        if v.startswith("cruce de docente "):
            conteo["docente"] += 1
        elif v.startswith("cruce de salón "):
            conteo["salon"] += 1
        elif v.startswith("cruce de grupo "):
            conteo["grupo"] += 1
        elif "no disponible el día" in v:
            conteo["disponibilidad"] += 1
        elif "horas_semanales=" in v:
            conteo["horas_no_cubiertas"] += 1
        elif "no autorizado para la asignatura" in v:
            conteo["docente_no_autorizado"] += 1
        else:
            conteo["formato_o_id"] += 1
    return conteo


def calcular_huecos_desglose(paquete: dict) -> tuple[int, int]:
    """Regresa (huecos_estudiantes, huecos_docentes) exactos con la fórmula del validador."""
    asigs = {a["id"] for a in paquete.get("asignaturas", [])}
    docs = {d["id"] for d in paquete.get("docentes", [])}
    horas_a: dict[str, dict[int, list[int]]] = {i: {} for i in asigs}
    horas_d: dict[str, dict[int, list[int]]] = {i: {} for i in docs}
    for c in paquete.get("asignaciones", []):
        aid, did, dia, ini = c.get("asignatura"), c.get("docente"), c.get("dia"), c.get("inicio")
        if aid in horas_a and isinstance(dia, int) and isinstance(ini, str) and ":" in ini:
            horas_a[aid].setdefault(dia, []).append(int(ini[:2]))
        if did in horas_d and isinstance(dia, int) and isinstance(ini, str) and ":" in ini:
            horas_d[did].setdefault(dia, []).append(int(ini[:2]))
    huecos_est = sum(_huecos(set(h)) for a in horas_a.values() for h in a.values())
    huecos_doc = sum(_huecos(set(h)) for d in horas_d.values() for h in d.values())
    return huecos_est, huecos_doc


def porcentaje_preferencias_cumplidas(asignaciones: list[dict], preferencias: list[dict] | None) -> float | None:
    """Porcentaje de preferencias 'prefiere' satisfechas por al menos una sesión compatible."""
    prefs = [r for r in (preferencias or []) if r.get("tipo") == "prefiere"]
    if not prefs:
        return None
    cumplidas = 0
    for p in prefs:
        objetivo = next((k for k in ("docente", "salon", "asignatura") if p.get(k)), None)
        if not objetivo:
            continue
        hi = int(str(p.get("inicio", "00:00"))[:2])
        hf = int(str(p.get("fin", "24:00"))[:2])
        dias = set(p.get("dias", []))
        satisfecha = any(
            a.get(objetivo) == p[objetivo]
            and a.get("dia") in dias
            and isinstance(a.get("inicio"), str)
            and ":" in a["inicio"]
            and hi <= int(a["inicio"][:2]) < hf
            for a in asignaciones
        )
        if satisfecha:
            cumplidas += 1
    return round(100.0 * cumplidas / len(prefs), 2)


def sesiones_movidas(original: list[dict], nuevo: list[dict]) -> tuple[int, int]:
    """Calcula (sesiones_movidas, sesiones_conservadas) para el escenario I4."""
    def _tupla(c: dict) -> tuple:
        return (c.get("asignatura"), c.get("docente"), c.get("salon"), c.get("dia"), c.get("inicio"))

    orig_set = [_tupla(c) for c in original]
    nuevo_rest = list([_tupla(c) for c in nuevo])
    conservadas = 0
    for t in orig_set:
        if t in nuevo_rest:
            conservadas += 1
            nuevo_rest.remove(t)
    movidas = len(orig_set) - conservadas
    return movidas, conservadas


def evaluar_horario(
    paquete: dict,
    escenario: str = "C",
    preferencias: list[dict] | None = None,
    asignaciones_originales: list[dict] | None = None,
    tiempo_seg: float | None = None,
) -> dict:
    """Evalúa un paquete con el validador oficial y calcula todas las métricas del proyecto."""
    pesos = PESOS[escenario]
    rep = validar(paquete, pesos)
    huecos_est, huecos_doc = calcular_huecos_desglose(paquete)
    pct_pref = porcentaje_preferencias_cumplidas(paquete.get("asignaciones", []), preferencias)
    resultado = {
        "valido": rep["valido"],
        "violaciones_duras": len(rep["violaciones_duras"]),
        "violaciones_por_tipo": clasificar_violaciones(rep["violaciones_duras"]),
        "detalle_violaciones": rep["violaciones_duras"],
        "penalizacion_blanda": rep["penalizacion_blanda"],
        "huecos_estudiantes": huecos_est,
        "huecos_docentes": huecos_doc,
        "preferencias_cumplidas_pct": pct_pref,
        "tiempo_seg": round(tiempo_seg, 4) if tiempo_seg is not None else None,
        "total_sesiones": len(paquete.get("asignaciones", [])),
    }
    if asignaciones_originales is not None:
        mov, cons = sesiones_movidas(asignaciones_originales, paquete.get("asignaciones", []))
        resultado["sesiones_movidas"] = mov
        resultado["sesiones_conservadas"] = cons
    return resultado


def ordenar_tabla_posiciones(filas: list[dict]) -> list[dict]:
    """Árbitro: primero válidos (menos violaciones duras), luego menor penalización blanda, luego tiempo."""
    return sorted(
        filas,
        key=lambda f: (
            0 if f["valido"] else 1,
            f["violaciones_duras"],
            f["penalizacion_blanda"],
            f["tiempo_seg"] if f["tiempo_seg"] is not None else 1e9,
        ),
    )


def comparar_metodos_instancia(
    paquete: dict,
    escenario: str = "C",
    limite_seg: float = 10.0,
    incluir_llm: bool = False,
    corridas_ag: int = 10,
    semilla: int = 42,
) -> dict:
    """Ejecuta y compara Manual (si existe), CP-SAT, Genético, Búsqueda Local y opcionalmente LLM directo."""
    import r2_cpsat
    import r3_genetico
    import r4_busqueda_local

    restricciones = paquete.get("restricciones") or None
    orig_asigs = paquete.get("asignaciones") or None
    reprogramar = bool(orig_asigs)
    resultados: list[dict] = []
    soluciones: dict[str, dict] = {}

    # 1. Horario manual de referencia (si la instancia lo incluye)
    if paquete.get("asignaciones_manual"):
        paq_man = copy.deepcopy(paquete)
        paq_man["asignaciones"] = copy.deepcopy(paquete["asignaciones_manual"])
        met = evaluar_horario(paq_man, escenario=escenario, preferencias=restricciones, tiempo_seg=0.0)
        resultados.append({"metodo": "Horario Manual (Ref.)", **met})
        soluciones["Horario Manual (Ref.)"] = paq_man

    # 2. CP-SAT (R2)
    t0 = time.perf_counter()
    paq_r2 = copy.deepcopy(paquete)
    try:
        r2_cpsat.procesar(
            paq_r2,
            escenario=escenario,
            limite_seg=limite_seg,
            reprogramar=reprogramar,
            restricciones=restricciones,
        )
        t_r2 = time.perf_counter() - t0
        met_r2 = evaluar_horario(
            paq_r2,
            escenario=escenario,
            preferencias=restricciones,
            asignaciones_originales=orig_asigs,
            tiempo_seg=t_r2,
        )
        resultados.append({"metodo": "CP-SAT (R2)", **met_r2})
        soluciones["CP-SAT (R2)"] = paq_r2
    except Exception as e:
        resultados.append({"metodo": "CP-SAT (R2)", "valido": False, "violaciones_duras": 999, "penalizacion_blanda": 999999, "tiempo_seg": round(time.perf_counter() - t0, 4), "error": str(e), "violaciones_por_tipo": {}, "huecos_estudiantes": 0, "huecos_docentes": 0})

    # 3. Algoritmo Genético (R3)
    paq_r3 = copy.deepcopy(paquete)
    _, stats_r3 = r3_genetico.optimizar_con_estadisticas(
        paq_r3,
        escenario=escenario,
        corridas=corridas_ag,
        limite_seg=limite_seg,
        semilla=semilla,
        restricciones=restricciones,
    )
    met_r3 = evaluar_horario(
        paq_r3,
        escenario=escenario,
        preferencias=restricciones,
        asignaciones_originales=orig_asigs,
        tiempo_seg=stats_r3["tiempo_total_seg"],
    )
    met_r3["stats_ag"] = {
        "corridas": stats_r3["corridas_ejecutadas"],
        "corridas_validas": stats_r3["corridas_validas"],
        "media_blanda": stats_r3["media_penalizacion_blanda"],
    }
    resultados.append({"metodo": f"Algoritmo Genético (R3, {stats_r3['corridas_ejecutadas']}c)", **met_r3})
    soluciones["Algoritmo Genético (R3)"] = paq_r3

    # 4. Búsqueda Local + Backtracking MRV + Reparación (R4)
    t0 = time.perf_counter()
    paq_r4 = copy.deepcopy(paquete)
    r4_busqueda_local.optimizar(
        paq_r4,
        escenario=escenario,
        limite_seg=limite_seg,
        semilla=semilla,
        restricciones=restricciones,
    )
    t_r4 = time.perf_counter() - t0
    met_r4 = evaluar_horario(
        paq_r4,
        escenario=escenario,
        preferencias=restricciones,
        asignaciones_originales=orig_asigs,
        tiempo_seg=t_r4,
    )
    resultados.append({"metodo": "Búsqueda Local + MRV (R4)", **met_r4})
    soluciones["Búsqueda Local + MRV (R4)"] = paq_r4

    # 5. LLM directo (sin y con correcciones del validador) si se solicita
    if incluir_llm:
        import r6_llm_explicador

        t0 = time.perf_counter()
        paq_llm, hist = r6_llm_explicador.generar_horario_llm(copy.deepcopy(paquete), correcciones_validador=2)
        t_llm = time.perf_counter() - t0
        if hist:
            h0 = hist[0]
            paq_0 = {**paquete, "asignaciones": h0["asignaciones"]}
            met_0 = evaluar_horario(paq_0, escenario=escenario, preferencias=restricciones, asignaciones_originales=orig_asigs, tiempo_seg=t_llm)
            if h0.get("error"):
                met_0["error"] = h0["error"]
            resultados.append({"metodo": "LLM Directo sin corr. (R6)", **met_0})
            soluciones["LLM Directo sin corr. (R6)"] = paq_0
        if len(hist) > 1:
            hf = hist[-1]
            paq_f = {**paquete, "asignaciones": hf["asignaciones"]}
            met_f = evaluar_horario(paq_f, escenario=escenario, preferencias=restricciones, asignaciones_originales=orig_asigs, tiempo_seg=t_llm)
            if hf.get("error"):
                met_f["error"] = hf["error"]
            resultados.append({"metodo": f"LLM Directo +{hf['ronda']} corr. (R6)", **met_f})
            soluciones[f"LLM Directo +{hf['ronda']} corr. (R6)"] = paq_f

    tabla = ordenar_tabla_posiciones(resultados)
    return {"escenario": escenario, "limite_seg": limite_seg, "tabla_posiciones": tabla, "soluciones": soluciones}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Compara todos los métodos sobre una instancia JSON")
    ap.add_argument("instancia", help="Ruta al JSON de la instancia")
    ap.add_argument("-e", "--escenario", default="C", choices=sorted(PESOS))
    ap.add_argument("--limite", type=float, default=10.0)
    ap.add_argument("--corridas-ag", type=int, default=10)
    ap.add_argument("--llm", action="store_true", help="Incluye LLM directo (requiere API/Ollama)")
    ap.add_argument("--salida", help="Guardar reporte JSON")
    args = ap.parse_args()

    paq = cargar_paquete(args.instancia)
    res = comparar_metodos_instancia(
        paq,
        escenario=args.escenario,
        limite_seg=args.limite,
        incluir_llm=args.llm,
        corridas_ag=args.corridas_ag,
    )
    resumen = {k: v for k, v in res.items() if k != "soluciones"}
    if args.salida:
        guardar_paquete(resumen, args.salida)
    print(json.dumps(resumen, ensure_ascii=False, indent=2))
