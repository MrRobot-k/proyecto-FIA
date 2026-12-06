"""R2: modelo CP-SAT (ortools). Escenarios A/B/C, reprogramación y restricciones fijas de R6."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ortools.sat.python import cp_model

from kit_comun import PESOS, candidatos, cargar_paquete, claves_conflicto, disponibilidad, guardar_paquete

PESO_CAMBIO = 5_000  # coste de no conservar una asignación previa (modo reprogramación)
ESCALA_OBJ = 100  # escala para priorizar huecos sobre desempates de preferencias


def _hueco_dia(model: cp_model.CpModel, z_list: list, horas_list: list[int]):
    """Coste de horas muertas entre la primera y la última clase del día (0 si no hay clases)."""
    if not z_list:
        return None
    g = model.NewBoolVar("")
    model.AddMaxEquality(g, z_list)
    maxv = model.NewIntVar(0, 23, "")
    model.AddMaxEquality(maxv, [h * z for h, z in zip(horas_list, z_list)])
    minv_raw = model.NewIntVar(0, 24, "")
    model.AddMinEquality(minv_raw, [h * z + 24 * (1 - z) for h, z in zip(horas_list, z_list)])
    minv = model.NewIntVar(0, 23, "")
    model.Add(minv == minv_raw).OnlyEnforceIf(g)
    model.Add(minv == 0).OnlyEnforceIf(g.Not())
    coste = model.NewIntVar(0, 24, "")
    model.Add(coste == maxv - minv + g - sum(z_list))
    return coste


def _cumple_prefiere(cand: dict, pref: dict) -> bool:
    objetivo = next((k for k in ("docente", "salon", "asignatura") if pref.get(k)), None)
    if not objetivo or cand[objetivo] != pref[objetivo]:
        return False
    if cand["dia"] not in pref.get("dias", []):
        return False
    hi = int(str(pref.get("inicio", "00:00"))[:2])
    hf = int(str(pref.get("fin", "24:00"))[:2])
    return hi <= int(cand["inicio"][:2]) < hf


def resolver(
    paquete: dict,
    escenario: str = "C",
    limite_seg: float = 15.0,
    reprogramar: bool = False,
    restricciones: list | None = None,
) -> list[dict]:
    pesos = PESOS[escenario]
    dominio = candidatos(paquete, restricciones)
    asigs = {a["id"]: a for a in paquete.get("asignaturas", [])}
    docs = {d["id"]: d for d in paquete.get("docentes", [])}
    orden = sorted(asigs)
    model = cp_model.CpModel()

    # Variables: un BoolVar por candidato viable de cada asignatura (sin simetría de slots)
    grupos: dict[tuple, list] = {}
    asig_vars: dict[str, list[tuple]] = {}
    for aid in orden:
        cands = dominio[aid]
        if not cands:
            raise ValueError(f"Sin candidatos viables para la asignatura {aid}")
        n = int(asigs[aid]["horas_semanales"])
        cohorte = asigs[aid].get("grupo")
        pares = []
        for c in cands:
            v = model.NewBoolVar("")
            pares.append((v, c))
            for clave in claves_conflicto(c):
                grupos.setdefault(clave, []).append(v)
            if cohorte:
                grupos.setdefault(("cohorte", cohorte, c["dia"], int(c["inicio"][:2])), []).append(v)
        model.Add(sum(v for v, _ in pares) == n)
        asig_vars[aid] = pares
    for vs in grupos.values():  # cruce docente / salón / grupo (restricciones duras)
        if len(vs) > 1:
            model.AddAtMostOne(vs)

    def _z(clave: tuple):
        vs = grupos.get(clave, [])
        if not vs:
            return None
        if len(vs) == 1:
            return vs[0]
        z = model.NewBoolVar("")
        model.Add(z == sum(vs))
        return z

    # Objetivo blando: huecos de estudiantes y de docentes según escenario
    terminos = []
    disp_a = {i: disponibilidad(e) for i, e in asigs.items()}
    disp_d = {i: disponibilidad(e) for i, e in docs.items()}
    for aid in orden:
        for dia, horas in sorted(disp_a[aid].items()):
            hs_zs = [(h, _z(("grupo", aid, dia, h))) for h in sorted(horas)]
            hs_zs = [(h, z) for h, z in hs_zs if z is not None]
            if len(hs_zs) >= 2:
                c = _hueco_dia(model, [z for _, z in hs_zs], [h for h, _ in hs_zs])
                if c is not None:
                    terminos.append(ESCALA_OBJ * pesos["estudiantes"] * c)
    for did, dd in sorted(disp_d.items()):
        for dia, horas in sorted(dd.items()):
            hs_zs = [(h, _z(("docente", did, dia, h))) for h in sorted(horas)]
            hs_zs = [(h, z) for h, z in hs_zs if z is not None]
            if len(hs_zs) >= 2:
                c = _hueco_dia(model, [z for _, z in hs_zs], [h for h, _ in hs_zs])
                if c is not None:
                    terminos.append(ESCALA_OBJ * pesos["docentes"] * c)

    # Desempate blando: respetar preferencias tipo 'prefiere' sin empeorar huecos oficiales
    prefs = [r for r in (restricciones or []) if r.get("tipo") == "prefiere"]
    if prefs:
        for pares in asig_vars.values():
            for v, c in pares:
                if not any(_cumple_prefiere(c, p) for p in prefs):
                    terminos.append(v)

    # Reprogramación: conserva previas posibles y penaliza los cambios
    if reprogramar:
        idx_previa: dict[tuple, object] = {}
        for pares in asig_vars.values():
            for v, c in pares:
                clave = (c["asignatura"], c["docente"], c["salon"], c["dia"], c["inicio"])
                idx_previa[clave] = v
        fijos, imposibles, vistos = [], 0, set()
        for p in paquete.get("asignaciones", []):
            clave = (p.get("asignatura"), p.get("docente"), p.get("salon"), p.get("dia"), p.get("inicio"))
            v = idx_previa.get(clave)
            if v is None or clave in vistos:
                imposibles += 1
                continue
            vistos.add(clave)
            fijos.append(v)
        terminos.append(imposibles * ESCALA_OBJ * PESO_CAMBIO)
        if fijos:
            terminos.append(ESCALA_OBJ * PESO_CAMBIO * (len(fijos) - sum(fijos)))
    if terminos:
        model.Minimize(sum(terminos))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = limite_seg
    solver.parameters.num_search_workers = 8
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"CP-SAT sin solución: {solver.StatusName(status)}")
    salida = []
    for aid in orden:
        for v, c in asig_vars[aid]:
            if solver.Value(v):
                salida.append(dict(c))
    salida.sort(key=lambda c: (c["dia"], c["inicio"], c["asignatura"]))
    return salida


def procesar(paquete: dict, **kwargs) -> dict:
    """Llena paquete['asignaciones'] y devuelve el paquete."""
    paquete["asignaciones"] = resolver(paquete, **kwargs)
    return paquete


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="R2: solver CP-SAT")
    ap.add_argument("json")
    ap.add_argument("-e", "--escenario", default="C", choices=sorted(PESOS))
    ap.add_argument("--limite", type=float, default=15.0, help="segundos de búsqueda")
    ap.add_argument("--reprogramar", action="store_true", help="conserva las asignaciones previas del JSON")
    ap.add_argument("--restricciones", help="JSON con restricciones fijas (salida de R6)")
    ap.add_argument("--salida", help="destino (por defecto sobrescribe la entrada)")
    a = ap.parse_args()
    paq = cargar_paquete(a.json)
    rest = None
    if a.restricciones:
        rest = json.loads(Path(a.restricciones).read_text(encoding="utf-8"))
        if isinstance(rest, dict):
            rest = rest.get("restricciones", [])
    procesar(paq, escenario=a.escenario, limite_seg=a.limite, reprogramar=a.reprogramar, restricciones=rest)
    destino = guardar_paquete(paq, a.salida or a.json)
    print(f"OK: {len(paq['asignaciones'])} asignaciones -> {destino}")
