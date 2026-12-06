"""Kit Común: contrato JSON, rejilla horaria, dominios de candidatos y pesos de escenario."""
from __future__ import annotations

import json
from pathlib import Path

# Pesos del objetivo blando: A prioriza estudiantes, B docentes, C equilibrio
PESOS = {
    "A": {"estudiantes": 20, "docentes": 5},
    "B": {"estudiantes": 5, "docentes": 20},
    "C": {"estudiantes": 10, "docentes": 10},
}


def cargar_paquete(ruta: str | Path) -> dict:
    return json.loads(Path(ruta).read_text(encoding="utf-8"))


def guardar_paquete(paquete: dict, ruta: str | Path) -> Path:
    destino = Path(ruta)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(paquete, ensure_ascii=False, indent=2), encoding="utf-8")
    return destino


def bloques_franja(f: dict) -> set[int]:
    """Horas completas (inicio en punto) contenidas en la franja."""
    ini = int(f["inicio"][:2]) * 60 + int(f["inicio"][3:5])
    fin = int(f["fin"][:2]) * 60 + int(f["fin"][3:5])
    h0 = -(-ini // 60) * 60  # primera hora completa >= ini
    return {h // 60 for h in range(h0, fin, 60) if h + 60 <= fin}


def disponibilidad(entidad: dict) -> dict[int, set[int]]:
    """dia -> horas disponibles."""
    disp: dict[int, set[int]] = {}
    for f in entidad.get("franjas", []):
        for dia in f.get("dias", []):
            disp.setdefault(dia, set()).update(bloques_franja(f))
    return disp


def claves_conflicto(c: dict) -> tuple:
    """Las 3 restricciones duras de una asignación: (tipo, id, dia, hora)."""
    h = int(c["inicio"][:2])
    return (
        ("docente", c["docente"], c["dia"], h),
        ("salón", c["salon"], c["dia"], h),
        ("grupo", c["asignatura"], c["dia"], h),
    )


def _bloqueado(cand: dict, restricciones: list | None) -> bool:
    # Restricción fija (R6) que excluye al candidato de su dominio
    for r in restricciones or []:
        if r.get("tipo") != "no_disponible":
            continue
        objetivo = next((k for k in ("docente", "salon", "asignatura") if r.get(k)), None)
        if not objetivo or cand[objetivo] != r[objetivo]:
            continue
        if cand["dia"] not in r.get("dias", []):
            continue
        hi = int(str(r.get("inicio", "00:00"))[:2])
        hf = int(str(r.get("fin", "24:00"))[:2])
        if hi <= int(cand["inicio"][:2]) < hf:
            return True
    return False


def candidatos(paquete: dict, restricciones: list | None = None) -> dict[str, list[dict]]:
    """Dominio por asignatura: todas las combinaciones docente×salón×bloque válidas."""
    docs = {d["id"]: d for d in paquete.get("docentes", [])}
    salones = {s["id"]: s for s in paquete.get("salones", [])}
    disp_d = {i: disponibilidad(e) for i, e in docs.items()}
    disp_s = {i: disponibilidad(e) for i, e in salones.items()}
    dominio: dict[str, list[dict]] = {}
    for asig in paquete.get("asignaturas", []):
        aid = asig["id"]
        permitidos = set(asig.get("docentes") or docs)
        salones_ok = set(asig.get("salones") or salones)
        disp_a = disponibilidad(asig)
        lista: list[dict] = []
        for did, ddisp in disp_d.items():
            if did not in permitidos:
                continue
            for sid, sdisp in disp_s.items():
                if sid not in salones_ok:
                    continue
                for dia, horas in disp_a.items():
                    comunes = horas & ddisp.get(dia, set()) & sdisp.get(dia, set())
                    for h in sorted(comunes):
                        cand = {
                            "asignatura": aid,
                            "docente": did,
                            "salon": sid,
                            "dia": dia,
                            "inicio": f"{h:02d}:00",
                        }
                        if not _bloqueado(cand, restricciones):
                            lista.append(cand)
        lista.sort(key=lambda c: (c["dia"], c["inicio"], c["docente"], c["salon"]))
        dominio[aid] = lista
    return dominio
