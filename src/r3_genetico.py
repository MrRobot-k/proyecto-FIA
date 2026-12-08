"""R3: algoritmo genético sobre el dominio de candidatos de R2 (fitness = validador)."""
from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from pathlib import Path

from kit_comun import PESOS, candidatos, cargar_paquete, claves_conflicto, guardar_paquete
from validador import fitness, validar


def _vars(paquete: dict) -> list[tuple[str, int]]:
    asigs = {a["id"]: a for a in paquete.get("asignaturas", [])}
    return [(aid, k) for aid in sorted(asigs) for k in range(int(asigs[aid]["horas_semanales"]))]


def _a_asignaciones(crom: tuple, vars_: list, dominio: dict) -> list[dict]:
    return [dict(dominio[aid][g]) for (aid, _), g in zip(vars_, crom)]


def _torneo(pob: list, k: int, fit, rng: random.Random) -> tuple:
    return max((rng.choice(pob) for _ in range(k)), key=fit)


def _claves_ext(cand: dict, cohortes: dict[str, str]) -> tuple:
    base = claves_conflicto(cand)
    coh = cohortes.get(cand["asignatura"])
    if coh:
        return base + (("cohorte", coh, cand["dia"], int(cand["inicio"][:2])),)
    return base


def _reparar_cromosoma(
    crom: tuple,
    vars_: list,
    dominio: dict,
    cohortes: dict[str, str],
    rng: random.Random,
    max_pasos: int = 8,
) -> tuple:
    """Repara genes en conflicto eligiendo un candidato con mínimos choques."""
    g = list(crom)
    for _ in range(max_pasos):
        conteo: dict[tuple, int] = {}
        claves_por_idx: list[tuple] = []
        for idx, ((aid, _), gi) in enumerate(zip(vars_, g)):
            cs = _claves_ext(dominio[aid][gi], cohortes)
            claves_por_idx.append(cs)
            for ck in cs:
                conteo[ck] = conteo.get(ck, 0) + 1
        conflictivos = [
            idx for idx, cs in enumerate(claves_por_idx) if any(conteo[ck] > 1 for ck in cs)
        ]
        if not conflictivos:
            break
        idx = rng.choice(conflictivos)
        aid = vars_[idx][0]
        # Quitar aporte actual para evaluar reemplazos
        for ck in claves_por_idx[idx]:
            conteo[ck] -= 1
        cands = dominio[aid]
        muestra = range(len(cands)) if len(cands) <= 40 else rng.sample(range(len(cands)), 40)
        mejor_gi = g[idx]
        mejor_col = 10**9
        for gi in muestra:
            col = sum(conteo.get(ck, 0) for ck in _claves_ext(cands[gi], cohortes))
            if col < mejor_col or (col == mejor_col and rng.random() < 0.3):
                mejor_col = col
                mejor_gi = gi
                if col == 0:
                    break
        g[idx] = mejor_gi
    return tuple(g)


def _nuevo_constructivo(
    vars_: list,
    dominio: dict,
    cohortes: dict[str, str],
    rng: random.Random,
) -> tuple:
    """Inicialización semi-greedy ordenada por MRV: evita choques duros cuando es posible."""
    orden = sorted(range(len(vars_)), key=lambda i: (len(dominio[vars_[i][0]]), rng.random()))
    g = [0] * len(vars_)
    ocup: set = set()
    for idx in orden:
        aid = vars_[idx][0]
        cands = dominio[aid]
        muestra = list(range(len(cands))) if len(cands) <= 40 else rng.sample(range(len(cands)), 40)
        libres = [gi for gi in muestra if not any(ck in ocup for ck in _claves_ext(cands[gi], cohortes))]
        elegido = rng.choice(libres) if libres else rng.choice(muestra)
        g[idx] = elegido
        ocup.update(_claves_ext(cands[elegido], cohortes))
    return _reparar_cromosoma(tuple(g), vars_, dominio, cohortes, rng, max_pasos=20)


def optimizar_con_estadisticas(
    paquete: dict,
    escenario: str = "C",
    poblacion: int = 60,
    generaciones: int = 120,
    corridas: int = 10,
    torneo: int = 3,
    mutacion: float = 0.2,
    p_reparacion: float = 0.35,
    limite_seg: float | None = None,
    semilla: int | None = None,
    restricciones: list | None = None,
) -> tuple[dict, dict]:
    """Ejecuta N corridas (por defecto 10) y devuelve (paquete, estadisticas)."""
    t0 = time.perf_counter()
    deadline = (t0 + limite_seg) if limite_seg is not None else None
    pesos = PESOS[escenario]
    dominio = candidatos(paquete, restricciones)
    vars_ = _vars(paquete)
    if any(not dominio[aid] for aid, _ in vars_):
        raise ValueError("Hay asignaturas sin candidatos viables")
    cohortes = {a["id"]: a["grupo"] for a in paquete.get("asignaturas", []) if a.get("grupo")}
    rng = random.Random(semilla)
    cache: dict[tuple, int] = {}

    def fit(crom: tuple) -> int:
        if crom not in cache:
            f = fitness({**paquete, "asignaciones": _a_asignaciones(crom, vars_, dominio)}, pesos)
            if cohortes:
                ocup_c: set = set()
                choques_c = 0
                for (aid, _), gi in zip(vars_, crom):
                    coh = cohortes.get(aid)
                    if not coh:
                        continue
                    c = dominio[aid][gi]
                    ck = (coh, c["dia"], int(c["inicio"][:2]))
                    if ck in ocup_c:
                        choques_c += 1
                    else:
                        ocup_c.add(ck)
                f -= 10_000 * choques_c
            cache[crom] = f
        return cache[crom]

    def nuevo(idx_ind: int) -> tuple:
        if idx_ind < poblacion // 2:
            return _nuevo_constructivo(vars_, dominio, cohortes, rng)
        return tuple(rng.randrange(len(dominio[aid])) for aid, _ in vars_)

    mejor, mejor_f = None, None
    resultados_corridas: list[dict] = []

    for c_idx in range(corridas):
        tc = time.perf_counter()
        if deadline is not None and c_idx > 0 and tc >= deadline:
            break
        deadline_c = (
            min(deadline, tc + max(0.05, (deadline - tc) / max(1, corridas - c_idx)))
            if deadline is not None
            else None
        )
        pob = [nuevo(i) for i in range(poblacion)]
        mejor_c = max(pob, key=fit)
        mejor_fc = fit(mejor_c)
        for _ in range(generaciones):
            if deadline_c is not None and time.perf_counter() >= deadline_c:
                break
            pob.sort(key=fit, reverse=True)  # fitness negativa: mayor = mejor
            if fit(pob[0]) > mejor_fc:
                mejor_c, mejor_fc = pob[0], fit(pob[0])
            hijos = pob[:2]  # elitismo
            while len(hijos) < poblacion:
                a, b = _torneo(pob, torneo, fit, rng), _torneo(pob, torneo, fit, rng)
                if rng.random() < 0.5:
                    h = tuple(x if rng.random() < 0.5 else y for x, y in zip(a, b))
                else:
                    corte = rng.randrange(1, max(2, len(a)))
                    h = a[:corte] + b[corte:]
                if rng.random() < mutacion:
                    i = rng.randrange(len(h))
                    g = list(h)
                    g[i] = rng.randrange(len(dominio[vars_[i][0]]))
                    h = tuple(g)
                if rng.random() < p_reparacion:
                    h = _reparar_cromosoma(h, vars_, dominio, cohortes, rng, max_pasos=8)
                hijos.append(h)
            pob = hijos
        pob.sort(key=fit, reverse=True)
        if fit(pob[0]) > mejor_fc:
            mejor_c, mejor_fc = pob[0], fit(pob[0])
        mejor_c = _reparar_cromosoma(mejor_c, vars_, dominio, cohortes, rng, max_pasos=25)
        mejor_fc = fit(mejor_c)
        rep_c = validar({**paquete, "asignaciones": _a_asignaciones(mejor_c, vars_, dominio)}, pesos)
        resultados_corridas.append(
            {
                "corrida": c_idx + 1,
                "fitness": mejor_fc,
                "valido": rep_c["valido"],
                "violaciones_duras": len(rep_c["violaciones_duras"]),
                "penalizacion_blanda": rep_c["penalizacion_blanda"],
                "tiempo_seg": round(time.perf_counter() - tc, 4),
            }
        )
        if mejor is None or mejor_fc > mejor_f:
            mejor, mejor_f = mejor_c, mejor_fc

    paquete["asignaciones"] = sorted(
        _a_asignaciones(mejor, vars_, dominio),
        key=lambda c: (c["dia"], c["inicio"], c["asignatura"]),
    )
    fits = [r["fitness"] for r in resultados_corridas]
    pens = [r["penalizacion_blanda"] for r in resultados_corridas]
    stats = {
        "corridas_ejecutadas": len(resultados_corridas),
        "mejor_fitness": max(fits),
        "peor_fitness": min(fits),
        "media_fitness": round(statistics.mean(fits), 2),
        "desv_fitness": round(statistics.pstdev(fits), 2) if len(fits) > 1 else 0.0,
        "media_penalizacion_blanda": round(statistics.mean(pens), 2),
        "corridas_validas": sum(1 for r in resultados_corridas if r["valido"]),
        "tiempo_total_seg": round(time.perf_counter() - t0, 4),
        "detalle_corridas": resultados_corridas,
    }
    return paquete, stats


def optimizar(
    paquete: dict,
    escenario: str = "C",
    poblacion: int = 60,
    generaciones: int = 120,
    corridas: int = 10,
    torneo: int = 3,
    mutacion: float = 0.2,
    limite_seg: float | None = None,
    semilla: int | None = None,
    restricciones: list | None = None,
) -> dict:
    """N corridas configurables (10 por defecto); devuelve el paquete con la mejor solución."""
    paq, _ = optimizar_con_estadisticas(
        paquete,
        escenario=escenario,
        poblacion=poblacion,
        generaciones=generaciones,
        corridas=corridas,
        torneo=torneo,
        mutacion=mutacion,
        limite_seg=limite_seg,
        semilla=semilla,
        restricciones=restricciones,
    )
    return paq


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="R3: algoritmo genético")
    ap.add_argument("json")
    ap.add_argument("-e", "--escenario", default="C", choices=sorted(PESOS))
    ap.add_argument("--poblacion", type=int, default=60)
    ap.add_argument("--generaciones", type=int, default=120)
    ap.add_argument("--corridas", type=int, default=10)
    ap.add_argument("--limite", type=float, default=None, help="límite total de tiempo en segundos")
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
    _, stats = optimizar_con_estadisticas(
        paq,
        escenario=a.escenario,
        poblacion=a.poblacion,
        generaciones=a.generaciones,
        corridas=a.corridas,
        limite_seg=a.limite,
        semilla=a.semilla,
        restricciones=rest,
    )
    destino = guardar_paquete(paq, a.salida or a.json)
    print(f"OK: {len(paq['asignaciones'])} asignaciones -> {destino} | stats: {stats['corridas_validas']}/{stats['corridas_ejecutadas']} válidas")
