"""R4: búsqueda local (hill climbing con reinicios) + backtracking MRV + reparación."""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

from kit_comun import PESOS, candidatos, cargar_paquete, claves_conflicto, guardar_paquete
from validador import fitness


def _clave(c: dict) -> tuple:
    return (c["docente"], c["salon"], c["dia"], c["inicio"])


def _claves_ext(c: dict, cohortes: dict[str, str]) -> tuple:
    base = claves_conflicto(c)
    coh = cohortes.get(c["asignatura"])
    if coh:
        return base + (("cohorte", coh, c["dia"], int(c["inicio"][:2])),)
    return base


def _vars(paquete: dict) -> list[tuple[str, int]]:
    asigs = {a["id"]: a for a in paquete.get("asignaturas", [])}
    return [(aid, k) for aid in sorted(asigs) for k in range(int(asigs[aid]["horas_semanales"]))]


def constructiva(
    paquete: dict,
    dominio: dict,
    rng: random.Random,
    cohortes: dict[str, str] | None = None,
) -> dict:
    """MRV voraz: en cada paso llena el slot con menos candidatos viables."""
    cohortes = cohortes or {}
    vars_ = _vars(paquete)
    pend = list(vars_)
    sol: dict[tuple, dict] = {}
    ocup: set = set()
    while pend:
        libres = {
            aid: [c for c in dominio[aid] if not any(k in ocup for k in _claves_ext(c, cohortes))]
            for aid in {a for a, _ in pend}
        }
        minimo = min(len(libres[a]) for a, _ in pend)
        var = rng.choice([(a, k) for a, k in pend if len(libres[a]) == minimo])
        if minimo > 0:
            elegido = rng.choice(libres[var[0]])
        else:  # sin candidatos libres: el que menos conflictos genera
            conteo = [(sum(1 for k in _claves_ext(c, cohortes) if k in ocup), c) for c in dominio[var[0]]]
            elegido = min(conteo, key=lambda t: t[0])[1]
        sol[var] = elegido
        ocup.update(_claves_ext(elegido, cohortes))
        pend.remove(var)
    return sol


def backtracking_mrv(
    paquete: dict,
    dominio: dict,
    rng: random.Random,
    cohortes: dict[str, str] | None = None,
    max_nodos: int = 4_000,
    deadline: float | None = None,
) -> dict | None:
    """Backtracking con heurística de menor dominio (MRV) y forward checking."""
    cohortes = cohortes or {}
    vars_ = _vars(paquete)
    pend = list(vars_)
    sol: dict[tuple, dict] = {}
    ocup: set = set()
    nodos = 0

    def _bt(restantes: list[tuple[str, int]]) -> bool:
        nonlocal nodos
        if not restantes:
            return True
        if nodos >= max_nodos or (deadline is not None and time.perf_counter() >= deadline):
            return False
        nodos += 1

        # Contar pendientes por asignatura para forward checking
        req: dict[str, int] = {}
        for aid, _ in restantes:
            req[aid] = req.get(aid, 0) + 1

        libres: dict[str, list[dict]] = {}
        for aid, cant in req.items():
            cand_aid = [c for c in dominio[aid] if not any(k in ocup for k in _claves_ext(c, cohortes))]
            # Forward checking: cada asignatura requiere al menos tantos bloques distintos como slots faltantes
            bloques_dist = {(c["dia"], c["inicio"]) for c in cand_aid}
            if len(bloques_dist) < cant:
                return False
            libres[aid] = cand_aid

        # MRV: elegir variable con menor dominio restante
        minimo = min(len(libres[aid]) for aid, _ in restantes)
        empatados = [v for v in restantes if len(libres[v[0]]) == minimo]
        var = rng.choice(empatados)
        idx_var = restantes.index(var)
        sig_rest = restantes[:idx_var] + restantes[idx_var + 1 :]

        cands = list(libres[var[0]])
        rng.shuffle(cands)
        # Ordenar ligeramente para favorecer bloques ya usados por esa asignatura (menos huecos)
        horas_aid = {(c["dia"], int(c["inicio"][:2])) for (a, _), c in sol.items() if a == var[0]}
        if horas_aid:
            cands.sort(
                key=lambda c: min(
                    abs(int(c["inicio"][:2]) - h) + (0 if c["dia"] == d else 10)
                    for d, h in horas_aid
                )
            )

        for cand in cands[:25]:  # acota ramificación por nodo
            claves = _claves_ext(cand, cohortes)
            sol[var] = cand
            ocup.update(claves)
            if _bt(sig_rest):
                return True
            ocup.difference_update(claves)
            sol.pop(var, None)
        return False

    return sol if _bt(pend) else None


def reparar(
    sol: dict,
    dominio: dict,
    rng: random.Random,
    cohortes: dict[str, str] | None = None,
    max_pasos: int = 150,
) -> dict:
    """Reparación por mínimos conflictos: reubica slots que chocan en restricciones duras."""
    cohortes = cohortes or {}
    actual = dict(sol)
    claves_sol = list(actual)
    for _ in range(max_pasos):
        conteo: dict[tuple, int] = {}
        por_var: dict[tuple, tuple] = {}
        for v in claves_sol:
            cs = _claves_ext(actual[v], cohortes)
            por_var[v] = cs
            for ck in cs:
                conteo[ck] = conteo.get(ck, 0) + 1
        conflictivos = [v for v in claves_sol if any(conteo[ck] > 1 for ck in por_var[v])]
        if not conflictivos:
            break
        v = rng.choice(conflictivos)
        for ck in por_var[v]:
            conteo[ck] -= 1
        cands = dominio[v[0]]
        muestra = cands if len(cands) <= 60 else rng.sample(cands, 60)
        mejor_c = actual[v]
        mejor_col = 10**9
        for cand in muestra:
            col = sum(conteo.get(ck, 0) for ck in _claves_ext(cand, cohortes))
            if col < mejor_col or (col == mejor_col and rng.random() < 0.25):
                mejor_col = col
                mejor_c = cand
                if col == 0:
                    break
        actual[v] = mejor_c
    return actual


def _vecino(sol: dict, idx: dict, rng: random.Random) -> dict | None:
    """Intercambia bloques o salones entre dos slots, o reasigna uno al azar."""
    claves = list(sol)
    if len(claves) < 2:
        objetivo = claves[0]
        nuevo_c = rng.choice(list(idx[objetivo[0]].values()))
        if _clave(nuevo_c) == _clave(sol[objetivo]):
            return None
        nuevo = dict(sol)
        nuevo[objetivo] = nuevo_c
        return nuevo
    (a1, k1), (a2, k2) = rng.sample(claves, 2)
    c1, c2 = sol[(a1, k1)], sol[(a2, k2)]
    modo = rng.choice(("bloque", "salon", "reasignar", "reasignar"))
    if modo == "reasignar":
        objetivo = rng.choice(claves)
        nuevo_c = rng.choice(list(idx[objetivo[0]].values()))
        nuevo = dict(sol)
        nuevo[objetivo] = nuevo_c
        return nuevo if _clave(nuevo_c) != _clave(sol[objetivo]) else None
    if modo == "bloque":
        n1, n2 = {**c1, "dia": c2["dia"], "inicio": c2["inicio"]}, {**c2, "dia": c1["dia"], "inicio": c1["inicio"]}
    else:
        n1, n2 = {**c1, "salon": c2["salon"]}, {**c2, "salon": c1["salon"]}
    if _clave(n1) in idx[a1] and _clave(n2) in idx[a2]:
        nuevo = dict(sol)
        nuevo[(a1, k1)], nuevo[(a2, k2)] = idx[a1][_clave(n1)], idx[a2][_clave(n2)]
        return nuevo
    return None


def optimizar(
    paquete: dict,
    escenario: str = "C",
    reinicios: int = 5,
    iteraciones: int = 300,
    limite_seg: float | None = None,
    semilla: int | None = None,
    restricciones: list | None = None,
) -> dict:
    t0 = time.perf_counter()
    deadline = (t0 + limite_seg) if limite_seg is not None else None
    pesos = PESOS[escenario]
    dominio = candidatos(paquete, restricciones)
    vars_ = _vars(paquete)
    if any(not dominio[aid] for aid, _ in vars_):
        raise ValueError("Hay asignaturas sin candidatos viables")
    cohortes = {a["id"]: a["grupo"] for a in paquete.get("asignaturas", []) if a.get("grupo")}
    idx = {aid: {_clave(c): c for c in cs} for aid, cs in dominio.items()}
    rng = random.Random(semilla)

    def fit(sol: dict) -> int:
        asignaciones = [dict(sol[v]) for v in vars_]
        f = fitness({**paquete, "asignaciones": asignaciones}, pesos)
        if cohortes:
            ocup_c: set = set()
            choques_c = 0
            for v in vars_:
                coh = cohortes.get(v[0])
                if not coh:
                    continue
                c = sol[v]
                ck = (coh, c["dia"], int(c["inicio"][:2]))
                if ck in ocup_c:
                    choques_c += 1
                else:
                    ocup_c.add(ck)
            f -= 10_000 * choques_c
        return f

    def aleatorio() -> dict:
        return {v: rng.choice(dominio[v[0]]) for v in vars_}

    mejor, mejor_f = None, None
    for r in range(reinicios):
        if deadline is not None and r > 0 and time.perf_counter() >= deadline:
            break
        if r == 0:
            sol = backtracking_mrv(paquete, dominio, rng, cohortes=cohortes, deadline=deadline)
            if sol is None:
                sol = reparar(constructiva(paquete, dominio, rng, cohortes), dominio, rng, cohortes)
        elif r == 1:
            sol = reparar(constructiva(paquete, dominio, rng, cohortes), dominio, rng, cohortes)
        else:
            sol = reparar(aleatorio(), dominio, rng, cohortes)
        f = fit(sol)
        for _ in range(iteraciones):
            if deadline is not None and time.perf_counter() >= deadline:
                break
            vec = _vecino(sol, idx, rng)
            if vec is None:
                continue
            fv = fit(vec)
            if fv > f:  # hill climbing: solo mejora estricta
                sol, f = vec, fv
        if mejor is None or f > mejor_f:
            mejor, mejor_f = sol, f
    paquete["asignaciones"] = sorted(
        (dict(mejor[v]) for v in vars_), key=lambda c: (c["dia"], c["inicio"], c["asignatura"])
    )
    return paquete


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="R4: búsqueda local, backtracking MRV y reparación")
    ap.add_argument("json")
    ap.add_argument("-e", "--escenario", default="C", choices=sorted(PESOS))
    ap.add_argument("--reinicios", type=int, default=5)
    ap.add_argument("--iteraciones", type=int, default=300)
    ap.add_argument("--limite", type=float, default=None, help="límite de tiempo en segundos")
    ap.add_argument("--restricciones", help="JSON con restricciones fijas (salida de R5/R6)")
    ap.add_argument("--semilla", type=int, default=None)
    ap.add_argument("--salida")
    a = ap.parse_args()
    paq = cargar_paquete(a.json)
    rest = None
    if a.restricciones:
        rest = json.loads(Path(a.restricciones).read_text(encoding="utf-8"))
        if isinstance(rest, dict):
            rest = rest.get("restricciones", [])
    optimizar(
        paq,
        escenario=a.escenario,
        reinicios=a.reinicios,
        iteraciones=a.iteraciones,
        limite_seg=a.limite,
        semilla=a.semilla,
        restricciones=rest,
    )
    destino = guardar_paquete(paq, a.salida or a.json)
    print(f"OK: {len(paq['asignaciones'])} asignaciones -> {destino}")
