"""Árbitro oficial: restricciones duras + penalización blanda del JSON de horarios."""
from __future__ import annotations

import re

from kit_comun import PESOS, claves_conflicto, disponibilidad

FITNESS_DURA = 10_000  # peso de cada violación dura en la fitness de R3/R4
_RE_HORA = re.compile(r"^\d{1,2}:\d{2}$")


def _huecos(horas: set[int]) -> int:
    """Horas muertas entre la primera y la última clase del día."""
    if not horas:
        return 0
    return max(horas) - min(horas) + 1 - len(horas)


def validar(paquete: dict, pesos: dict | None = None) -> dict:
    """-> {"valido": bool, "violaciones_duras": [str], "penalizacion_blanda": int}"""
    pesos = pesos or PESOS["C"]
    viol: list[str] = []
    docs = {d["id"]: d for d in paquete.get("docentes", [])}
    asigs = {a["id"]: a for a in paquete.get("asignaturas", [])}
    salones = {s["id"]: s for s in paquete.get("salones", [])}
    disp_d = {i: disponibilidad(e) for i, e in docs.items()}
    disp_a = {i: disponibilidad(e) for i, e in asigs.items()}
    disp_s = {i: disponibilidad(e) for i, e in salones.items()}
    ocup: dict[tuple, int] = {}
    horas_a: dict[str, dict[int, list[int]]] = {i: {} for i in asigs}
    horas_d: dict[str, dict[int, list[int]]] = {i: {} for i in docs}

    for n, a in enumerate(paquete.get("asignaciones", []), start=1):
        ref = f"asignación #{n}"
        aid = a.get("asignatura")
        did = a.get("docente")
        sid = a.get("salon")
        dia = a.get("dia")
        ini = a.get("inicio")
        fallos = []
        if aid not in asigs:
            fallos.append(f"asignatura desconocida {aid!r}")
        if did not in docs:
            fallos.append(f"docente desconocido {did!r}")
        if sid not in salones:
            fallos.append(f"salón desconocido {sid!r}")
        if not isinstance(dia, int) or not 1 <= dia <= 7:
            fallos.append(f"día inválido {dia!r}")
        if not (isinstance(ini, str) and _RE_HORA.match(ini) and ini.endswith(":00")):
            fallos.append(f"bloque inválido {ini!r} (debe ser HH:00)")
        if fallos:
            viol.append(f"{ref}: " + "; ".join(fallos))
            continue
        hora = int(ini[:2])
        if asigs[aid].get("docentes") and did not in asigs[aid]["docentes"]:
            viol.append(f"{ref}: docente {did} no autorizado para la asignatura {aid}")
        for clave in claves_conflicto(
            {"docente": did, "salon": sid, "asignatura": aid, "dia": dia, "inicio": ini}
        ):
            if clave in ocup:
                viol.append(
                    f"cruce de {clave[0]} {clave[1]} el día {clave[2]} a las {clave[3]:02d}:00 "
                    f"({ref} y #{ocup[clave]})"
                )
            else:
                ocup[clave] = n
        for tipo, eid, disp in (
            ("docente", did, disp_d),
            ("salón", sid, disp_s),
            ("asignatura", aid, disp_a),
        ):
            if hora not in disp.get(eid, {}).get(dia, set()):
                viol.append(f"{ref}: {tipo} {eid} no disponible el día {dia} a las {ini}")
        horas_a[aid].setdefault(dia, []).append(hora)
        horas_d[did].setdefault(dia, []).append(hora)

    for aid, a in asigs.items():
        total = sum(len(v) for v in horas_a.get(aid, {}).values())
        if total != a.get("horas_semanales"):
            viol.append(
                f"asignatura {aid}: horas_semanales={a.get('horas_semanales')} "
                f"pero hay {total} programadas"
            )

    huecos_est = sum(_huecos(set(h)) for a in horas_a.values() for h in a.values())
    huecos_doc = sum(_huecos(set(h)) for d in horas_d.values() for h in d.values())
    penal = pesos["estudiantes"] * huecos_est + pesos["docentes"] * huecos_doc
    return {"valido": not viol, "violaciones_duras": viol, "penalizacion_blanda": int(penal)}


def fitness(paquete: dict, pesos: dict | None = None) -> int:
    """Mayor es mejor: -(duras*FITNESS_DURA + blandas)."""
    r = validar(paquete, pesos)
    return -(FITNESS_DURA * len(r["violaciones_duras"]) + r["penalizacion_blanda"])
