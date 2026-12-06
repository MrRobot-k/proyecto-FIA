"""R5: extracción de preferencias docentes vía LLM (compatible OpenAI/Ollama) + métricas."""
from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path

# Config de la app (data/llm.json): la clave vive aquí, nunca se exporta en la terminal
_CONFIG = Path(__file__).resolve().parent.parent / "data" / "llm.json"


def _cfg(campo: str, env: str, defecto: str) -> str:
    v = os.environ.get(env)
    if v:
        return v
    if _CONFIG.exists():
        try:
            v = json.loads(_CONFIG.read_text(encoding="utf-8")).get(campo)
        except (OSError, ValueError):
            v = None
        if v:
            return v
    return defecto

SISTEMA = (
    "Eres un extractor de datos. Traduce el texto a JSON con la clave 'restricciones', "
    "una lista de objetos PLANOS con claves: tipo ('no_disponible' o 'prefiere'); "
    "una sola clave de objetivo con el id ('docente': 'D1', o 'salon': 'S1', o 'asignatura': 'A1'); "
    "dias (1=lunes..7=domingo); inicio y fin ('HH:MM', 24:00 si es todo el día). "
    "No anides el objetivo en otro objeto. Usa solo los ids del esquema, no inventes. "
    "Responde SOLO con JSON válido."
)


def construir_prompt(texto: str, esquema: dict) -> str:
    return (
        f"Esquema de ids:\n{json.dumps(esquema, ensure_ascii=False, indent=2)}\n\n"
        f"Preferencias del docente:\n{texto}"
    )


def llamar_llm(
    prompt: str,
    modelo: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    temperatura: float = 0.0,
    timeout: float = 120.0,
    sistema: str | None = None,
) -> str:
    """POST /chat/completions compatible con OpenAI y con Ollama.

    Config por prioridad: argumentos > variables de entorno > data/llm.json > Ollama local.
    """
    modelo = modelo or _cfg("modelo", "LLM_MODELO", "llama3.1")
    base_url = base_url or _cfg("base_url", "LLM_BASE_URL", "http://localhost:11434/v1")
    api_key = api_key or _cfg("api_key", "LLM_API_KEY", "ollama")
    sys_msg = SISTEMA if sistema is None else sistema
    mensajes = [{"role": "user", "content": prompt}]
    if sys_msg:
        mensajes.insert(0, {"role": "system", "content": sys_msg})
    cuerpo = json.dumps(
        {
            "model": modelo,
            "temperature": temperatura,
            "messages": mensajes,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=cuerpo,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        datos = json.loads(resp.read().decode("utf-8"))
    return datos["choices"][0]["message"]["content"]


def _limpiar_json(texto: str) -> dict:
    t = re.sub(r"^```(?:json)?|```$", "", texto.strip(), flags=re.M).strip()
    return json.loads(t[t.find("{"): t.rfind("}") + 1])


def _hora_hhmm(valor: str) -> str:
    h, _, m = str(valor).strip().partition(":")
    return f"{int(h):02d}:{int(m or 0):02d}"


def _normalizar(r: dict) -> dict:
    obj = r.get("objetivo")
    if isinstance(obj, dict):  # el LLM a veces anida: {"objetivo": {"docente": "D1"}}
        r = {k: v for k, v in r.items() if k != "objetivo"}
        r.update(obj)
    if r.get("tipo") not in ("no_disponible", "prefiere"):
        raise ValueError(f"tipo inválido en restricción: {r!r}")
    objetivo = next((k for k in ("docente", "salon", "asignatura") if r.get(k)), None)
    if not objetivo:
        raise ValueError(f"restricción sin objetivo: {r!r}")
    dias = [int(d) for d in r.get("dias", [])]
    if not dias or any(not 1 <= d <= 7 for d in dias):
        raise ValueError(f"días inválidos en restricción: {r!r}")
    return {
        "tipo": r["tipo"],
        objetivo: str(r[objetivo]).strip(),
        "dias": sorted(set(dias)),
        "inicio": _hora_hhmm(r.get("inicio", "00:00")),
        "fin": _hora_hhmm(r.get("fin", "24:00")),
    }


def extraer_preferencias(texto: str, esquema: dict, **cfg) -> list[dict]:
    """Texto en español -> lista de restricciones JSON estructuradas."""
    crudo = llamar_llm(construir_prompt(texto, esquema), **cfg)
    datos = _limpiar_json(crudo)
    if isinstance(datos, dict):
        datos = datos.get("restricciones", [])
    salida: list[dict] = []
    for r in datos:
        try:
            salida.append(_normalizar(r))
        except (ValueError, TypeError):
            continue
    return salida


def esquema_de(paquete: dict) -> dict:
    return {
        "docentes": [{"id": d["id"], "nombre": d["nombre"]} for d in paquete.get("docentes", [])],
        "salones": [{"id": s["id"], "nombre": s["nombre"]} for s in paquete.get("salones", [])],
        "asignaturas": [{"id": a["id"], "nombre": a["nombre"]} for a in paquete.get("asignaturas", [])],
    }


def _clave(r: dict) -> tuple:
    return tuple(sorted((k, tuple(v) if isinstance(v, list) else v) for k, v in r.items()))


def metricas(predichas: list[dict], referencia: list[dict]) -> dict:
    """Precisión, Recall y F1 sobre restricciones normalizadas."""
    P = {_clave(_normalizar(r)) for r in predichas}
    R = {_clave(_normalizar(r)) for r in referencia}
    tp = len(P & R)
    precision = tp / len(P) if P else 0.0
    recall = tp / len(R) if R else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}


def metricas_por_tipo(predichas: list[dict], referencia: list[dict]) -> dict[str, dict]:
    """Precisión, Recall y F1 globales y desglosados por tipo de restricción."""
    tipos = sorted(
        {"no_disponible", "prefiere"}
        | {r.get("tipo") for r in predichas if r.get("tipo")}
        | {r.get("tipo") for r in referencia if r.get("tipo")}
    )
    resultado = {"global": metricas(predichas, referencia)}
    for t in tipos:
        pt = [r for r in predichas if r.get("tipo") == t]
        rt = [r for r in referencia if r.get("tipo") == t]
        resultado[t] = metricas(pt, rt)
    return resultado


def evaluar_extraccion(casos: list[dict], esquema: dict, **cfg) -> dict:
    """Evalúa extracción LLM sobre lista de casos {'id', 'texto', 'referencia'}."""
    todas_pred: list[dict] = []
    todas_ref: list[dict] = []
    detalle: list[dict] = []
    for idx, caso in enumerate(casos):
        cid = caso.get("id", f"caso_{idx + 1}")
        ref = [_normalizar(r) for r in caso.get("referencia", [])]
        pred = extraer_preferencias(caso["texto"], esquema, **cfg)
        # Etiquetar con el índice de caso para evitar colisiones entre casos
        todas_pred.extend([{**r, "_caso": cid} for r in pred])
        todas_ref.extend([{**r, "_caso": cid} for r in ref])
        detalle.append({"id": cid, "predichas": pred, "referencia": ref, "metricas": metricas(pred, ref)})

    def _m_con_caso(p_list: list[dict], r_list: list[dict]) -> dict:
        P = {(x["_caso"], _clave({k: v for k, v in x.items() if k != "_caso"})) for x in p_list}
        R = {(x["_caso"], _clave({k: v for k, v in x.items() if k != "_caso"})) for x in r_list}
        tp = len(P & R)
        prec = tp / len(P) if P else 0.0
        rec = tp / len(R) if R else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        return {"precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4), "tp": tp, "fp": len(P - R), "fn": len(R - P)}

    por_tipo = {"global": _m_con_caso(todas_pred, todas_ref)}
    for t in ("no_disponible", "prefiere"):
        por_tipo[t] = _m_con_caso(
            [x for x in todas_pred if x["tipo"] == t],
            [x for x in todas_ref if x["tipo"] == t],
        )
    return {"metricas": por_tipo, "casos": detalle}


if __name__ == "__main__":
    import sys

    from kit_comun import cargar_paquete

    if len(sys.argv) != 3:
        sys.exit("Uso: python r5_llm_extractor.py paquete.json preferencias.txt")
    paq = cargar_paquete(sys.argv[1])
    texto = open(sys.argv[2], encoding="utf-8").read()
    print(json.dumps(extraer_preferencias(texto, esquema_de(paq)), ensure_ascii=False, indent=2))
