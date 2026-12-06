"""R6: explicador de conflictos y traducción de pedidos en lenguaje natural a restricciones fijas."""
from __future__ import annotations

import argparse
import json
import re
import unicodedata

from kit_comun import cargar_paquete, guardar_paquete
from r5_llm_extractor import _limpiar_json, _normalizar, esquema_de, extraer_preferencias, llamar_llm
from validador import validar

_DIAS = ["LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES", "SABADO", "DOMINGO"]

SISTEMA_EXPLICADOR = (
    "Eres el explicador de un generador de horarios académicos de ITIID. "
    "Responde en español claro, estructurado y breve. "
    "Nunca inventes asignaciones nuevas por tu cuenta ni modifiques el JSON."
)

SISTEMA_HORARIO_DIRECTO = (
    "Eres un generador de horarios universitarios. Responde EXCLUSIVAMENTE con un objeto JSON válido "
    "con la clave 'asignaciones', una lista de objetos con claves exactas: "
    "'asignatura' (str), 'docente' (str), 'salon' (str), 'dia' (int 1..7), 'inicio' ('HH:00'). "
    "Respeta disponibilidad, docentes permitidos, horas_semanales y no cruces."
)


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in s if not unicodedata.combining(c)).upper().strip()


# ------------------------------------------------------------------ R6a: explicar
def construir_prompt_explicacion(reporte: dict, paquete: dict) -> str:
    """Prompt para el LLM: explica conflictos en español claro, sin decidir asignaciones."""
    resumen = {
        "violaciones_duras": reporte.get("violaciones_duras", []),
        "penalizacion_blanda": reporte.get("penalizacion_blanda", 0),
        "total_docentes": len(paquete.get("docentes", [])),
        "total_asignaturas": len(paquete.get("asignaturas", [])),
        "total_salones": len(paquete.get("salones", [])),
    }
    return (
        "Explica en español claro y breve cada conflicto del reporte: por qué ocurre "
        "y sugiere ajustes concretos (cambiar docente, salón u horario). "
        "NO modifiques datos ni decidas asignaciones por tu cuenta; solo explica y sugiere.\n\n"
        f"Reporte del validador:\n{json.dumps(resumen, ensure_ascii=False, indent=2)}"
    )


def _resumen_fallback(reporte: dict) -> str:
    viol = reporte.get("violaciones_duras", [])
    lineas = [f"El validador detectó {len(viol)} conflicto(s) duro(s):"]
    lineas += [f"  - {v}" for v in viol] or ["  - ninguno"]
    if reporte.get("penalizacion_blanda"):
        lineas.append(
            f"Penalización blanda: {reporte['penalizacion_blanda']} puntos "
            "(horas muertas de estudiantes/docentes)."
        )
    return "\n".join(lineas)


def explicar(reporte: dict, paquete: dict, **cfg) -> str:
    """Llama al LLM; si la API no responde, cae a un resumen determinista."""
    try:
        return llamar_llm(
            construir_prompt_explicacion(reporte, paquete),
            sistema=SISTEMA_EXPLICADOR,
            **cfg,
        )
    except Exception as e:  # API caída no debe tumbar el pipeline
        return _resumen_fallback(reporte) + f"\n(LLM no disponible: {e})"


# ------------------------------------------------------- R6b: pedido -> restricción
def _entidad(p: str, paquete: dict) -> tuple[str, str]:
    """Identifica docente/salón/grupo por nombre o id (la coincidencia más larga gana)."""
    encontrados = []
    for clave, campo in (("docentes", "docente"), ("salones", "salon"), ("asignaturas", "asignatura")):
        for e in paquete.get(clave, []):
            nombre = _norm(e.get("nombre", ""))
            eid = str(e["id"]).upper()
            if nombre and nombre in p:
                encontrados.append((len(nombre), campo, e["id"]))
            if re.search(rf"\b{re.escape(eid)}\b", p):
                encontrados.append((len(eid), campo, e["id"]))
    if not encontrados:
        raise ValueError("No se identificó docente, salón ni grupo en el pedido")
    _, campo, eid = max(encontrados, key=lambda t: t[0])
    return eid, campo


def _dias(p: str) -> list[int]:
    if "ENTRE SEMANA" in p:
        return [1, 2, 3, 4, 5]
    if "FIN DE SEMANA" in p:
        return [6, 7]
    if "TODOS LOS DIAS" in p or "TODO EL DIA" in p:
        return [1, 2, 3, 4, 5, 6, 7]
    dias = [i for i, nombre in enumerate(_DIAS, start=1) if nombre in p]
    return dias or [1, 2, 3, 4, 5, 6, 7]  # sin día explícito: todo el período


def _horas(p: str) -> tuple[str, str]:
    m = re.search(r"DE\s+(\d{1,2})(?::(\d{2}))?\s*(?:A|AL|HASTA)\s+(\d{1,2})(?::(\d{2}))?", p)
    if m:
        h1, mi1, h2, mi2 = m.groups()
        ini, fin = f"{int(h1):02d}:{int(mi1 or 0):02d}", f"{int(h2):02d}:{int(mi2 or 0):02d}"
    else:
        m = re.search(r"(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})", p)
        if m:
            ini, fin = f"{int(m.group(1)):02d}:{m.group(2)}", f"{int(m.group(3)):02d}:{m.group(4)}"
        else:
            ini, fin = "00:00", "24:00"  # todo el día
    if int(fin[:2]) <= int(ini[:2]):
        raise ValueError(f"Rango horario inválido: {ini}-{fin}")
    return ini, fin


def traducir_pedido(pedido: str, paquete: dict) -> list[dict]:
    """'el docente García no puede los miércoles de 10 a 12'
    -> [{"tipo":"no_disponible","docente":"D1","dias":[3],"inicio":"10:00","fin":"12:00"}]
    Lista lista para pasarle a r2_cpsat.resolver(restricciones=...)."""
    p = _norm(pedido)
    eid, campo = _entidad(p, paquete)
    ini, fin = _horas(p)
    tipo = "prefiere" if "PREFIER" in p else "no_disponible"
    return [{"tipo": tipo, campo: eid, "dias": _dias(p), "inicio": ini, "fin": fin}]


def traducir_pedido_llm(pedido: str, paquete: dict, **cfg) -> list[dict]:
    """Traduce un pedido de cambio usando el LLM con respaldo determinista."""
    try:
        res = extraer_preferencias(pedido, esquema_de(paquete), **cfg)
        if res:
            return [_normalizar(r) for r in res]
    except Exception:
        pass
    return traducir_pedido(pedido, paquete)


# ----------------------------------------- R6c: horario pedido directo al LLM
def construir_prompt_horario_directo(paquete: dict) -> str:
    """Construye el prompt para pedir al LLM un horario completo sin optimizador."""
    datos = {
        "docentes": paquete.get("docentes", []),
        "asignaturas": paquete.get("asignaturas", []),
        "salones": paquete.get("salones", []),
    }
    return (
        "Genera un horario completo para estos datos en formato JSON "
        '{"asignaciones": [{"asignatura": "A1", "docente": "D1", "salon": "S1", "dia": 1, "inicio": "07:00"}]}. '
        "Cada bloque dura 1 hora (inicio en punto HH:00) y debes cubrir exactamente horas_semanales "
        "de cada asignatura, respetando franjas disponibles y evitando cruces de docente, salón y asignatura.\n\n"
        f"Datos:\n{json.dumps(datos, ensure_ascii=False, indent=2)}"
    )


def _construir_prompt_correccion(paquete: dict, asignaciones: list[dict], reporte: dict) -> str:
    return (
        "Tu horario anterior tiene errores detectados por el validador oficial. "
        "Corrige las violaciones devolviendo el JSON completo corregido con la clave 'asignaciones'.\n\n"
        f"Violaciones detectadas ({len(reporte['violaciones_duras'])}):\n"
        + "\n".join(f"- {v}" for v in reporte["violaciones_duras"][:40])
        + f"\n\nAsignaciones actuales:\n{json.dumps({'asignaciones': asignaciones}, ensure_ascii=False)}"
        + f"\n\nDatos del problema:\n{json.dumps({'docentes': paquete.get('docentes', []), 'asignaturas': paquete.get('asignaturas', []), 'salones': paquete.get('salones', [])}, ensure_ascii=False)}"
    )


def _parsear_asignaciones_llm(texto: str) -> list[dict]:
    datos = _limpiar_json(texto)
    if isinstance(datos, dict):
        asigs = datos.get("asignaciones", [])
    elif isinstance(datos, list):
        asigs = datos
    else:
        asigs = []
    return [a for a in asigs if isinstance(a, dict)]


def generar_horario_llm(
    paquete: dict,
    correcciones_validador: int = 2,
    **cfg,
) -> tuple[dict, list[dict]]:
    """Pide un horario directo al LLM (ronda 0 = sin correcciones) y opcionalmente
    itera enviándole los errores del validador oficial."""
    historial: list[dict] = []
    asignaciones: list[dict] = []

    try:
        crudo = llamar_llm(
            construir_prompt_horario_directo(paquete),
            sistema=SISTEMA_HORARIO_DIRECTO,
            **cfg,
        )
        asignaciones = _parsear_asignaciones_llm(crudo)
        error_parse = None
    except Exception as e:
        error_parse = str(e)

    paq_eval = {**paquete, "asignaciones": asignaciones}
    rep = validar(paq_eval)
    historial.append(
        {
            "ronda": 0,
            "modo": "sin_correcciones",
            "reporte": rep,
            "error": error_parse,
            "asignaciones": list(asignaciones),
        }
    )

    for ronda in range(1, correcciones_validador + 1):
        if rep["valido"]:
            break
        try:
            crudo = llamar_llm(
                _construir_prompt_correccion(paquete, asignaciones, rep),
                sistema=SISTEMA_HORARIO_DIRECTO,
                **cfg,
            )
            asignaciones = _parsear_asignaciones_llm(crudo)
            error_parse = None
        except Exception as e:
            error_parse = str(e)
        paq_eval = {**paquete, "asignaciones": asignaciones}
        rep = validar(paq_eval)
        historial.append(
            {
                "ronda": ronda,
                "modo": "con_correcciones",
                "reporte": rep,
                "error": error_parse,
                "asignaciones": list(asignaciones),
            }
        )

    paquete_salida = {**paquete, "asignaciones": asignaciones}
    return paquete_salida, historial


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="R6: explica conflictos, traduce pedidos o genera horario directo vía LLM")
    ap.add_argument("json")
    ap.add_argument("pedido", nargs="?", help="texto en lenguaje natural, p. ej. \"el docente X no puede los miércoles\"")
    ap.add_argument("--explicar", action="store_true", help="explica con el LLM las violaciones del validador")
    ap.add_argument("--generar-horario", action="store_true", help="pide el horario directamente al LLM y lo valida")
    ap.add_argument("--correcciones", type=int, default=2, help="rondas de corrección con el validador")
    ap.add_argument("--salida", help="archivo JSON de salida")
    a = ap.parse_args()
    paq = cargar_paquete(a.json)
    if a.explicar:
        print(explicar(validar(paq), paq))
        raise SystemExit(0)
    if a.generar_horario:
        salida, hist = generar_horario_llm(paq, correcciones_validador=a.correcciones)
        if a.salida:
            guardar_paquete(salida, a.salida)
        for h in hist:
            rep = h["reporte"]
            print(
                f"Ronda {h['ronda']} ({h['modo']}): valido={rep['valido']}, "
                f"duras={len(rep['violaciones_duras'])}, blanda={rep['penalizacion_blanda']}"
            )
        raise SystemExit(0)
    if not a.pedido:
        ap.error("indica un pedido, --explicar o --generar-horario")
    rest = {"restricciones": traducir_pedido(a.pedido, paq)}
    if a.salida:
        guardar_paquete(rest, a.salida)
    print(json.dumps(rest, ensure_ascii=False, indent=2))
