"""Genera las instancias oficiales (I1..I5), plantilla Excel y preferencias R5 a partir del libro real."""
from __future__ import annotations

import copy
from pathlib import Path

import pandas as pd

from kit_comun import guardar_paquete
from r1_data import procesar as procesar_excel
from r1_data import revisar_faltantes
import r2_cpsat
from validador import validar

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
INST_DIR = DATA_DIR / "instancias"
EXCEL_REAL = ROOT_DIR / "20263 PlaneaciónITIAula.xlsx"


def _construir_i1() -> dict:
    """I1: instancia pública estilo ITC-2007 adaptada al JSON del Kit Común."""
    return {
        "version": "1.0",
        "id": "I1",
        "nombre": "ITC-2007 Adaptada (Benchmark Base)",
        "descripcion": "Instancia tipo curriculum-based timetabling (6 docentes, 8 cursos, 4 aulas).",
        "docentes": [
            {"id": "P01", "nombre": "Profesor 01 (ITC)", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "14:00"}]},
            {"id": "P02", "nombre": "Profesor 02 (ITC)", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "09:00", "fin": "16:00"}]},
            {"id": "P03", "nombre": "Profesor 03 (ITC)", "franjas": [{"dias": [1, 2, 3, 5], "inicio": "08:00", "fin": "15:00"}]},
            {"id": "P04", "nombre": "Profesor 04 (ITC)", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "10:00", "fin": "17:00"}]},
            {"id": "P05", "nombre": "Profesor 05 (ITC)", "franjas": [{"dias": [2, 3, 4, 5], "inicio": "08:00", "fin": "15:00"}]},
            {"id": "P06", "nombre": "Profesor 06 (ITC)", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "16:00"}]},
        ],
        "asignaturas": [
            {"id": "C01", "nombre": "Algoritmos", "horas_semanales": 4, "docentes": ["P01"], "grupo": "G1", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "16:00"}]},
            {"id": "C02", "nombre": "Estructuras Discretas", "horas_semanales": 3, "docentes": ["P02"], "grupo": "G1", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "16:00"}]},
            {"id": "C03", "nombre": "Arquitectura de Computadoras", "horas_semanales": 3, "docentes": ["P03"], "grupo": "G1", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "16:00"}]},
            {"id": "C04", "nombre": "Bases de Datos", "horas_semanales": 4, "docentes": ["P04"], "grupo": "G2", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "17:00"}]},
            {"id": "C05", "nombre": "Sistemas Operativos", "horas_semanales": 3, "docentes": ["P05"], "grupo": "G2", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "17:00"}]},
            {"id": "C06", "nombre": "Redes de Datos", "horas_semanales": 3, "docentes": ["P01", "P06"], "grupo": "G2", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "17:00"}]},
            {"id": "C07", "nombre": "Compiladores", "horas_semanales": 3, "docentes": ["P06"], "grupo": "G3", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "17:00"}]},
            {"id": "C08", "nombre": "Inteligencia Artificial", "horas_semanales": 3, "docentes": ["P02", "P04"], "grupo": "G3", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "17:00"}]},
        ],
        "salones": [
            {"id": "R01", "nombre": "Aula Magna 1", "capacidad": 40, "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "18:00"}]},
            {"id": "R02", "nombre": "Aula 2", "capacidad": 35, "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "18:00"}]},
            {"id": "R03", "nombre": "Lab. Sistemas", "capacidad": 30, "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "18:00"}]},
            {"id": "R04", "nombre": "Lab. Redes", "capacidad": 30, "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "18:00"}]},
        ],
        "asignaciones": [],
    }


def _subconjunto_grupos(base: dict, grupos: set[str], ident: str, nombre: str, descripcion: str) -> dict:
    """Extrae un subconjunto coherente de grupos reales desde el paquete del Excel 2026-3."""
    asigs = [copy.deepcopy(a) for a in base["asignaturas"] if a.get("grupo") in grupos]
    aids = {a["id"] for a in asigs}
    dids = {d for a in asigs for d in a.get("docentes", [])}
    sids = {s for a in asigs for s in a.get("salones", [])}
    docs = [copy.deepcopy(d) for d in base["docentes"] if d["id"] in dids]
    sals = [copy.deepcopy(s) for s in base["salones"] if s["id"] in sids]
    manual = [copy.deepcopy(m) for m in base.get("asignaciones_manual", []) if m["asignatura"] in aids]
    prefs = {k: v for k, v in base.get("preferencias_docentes", {}).items() if k in dids}
    return {
        "version": base.get("version", "1.0"),
        "id": ident,
        "nombre": nombre,
        "descripcion": descripcion,
        "bloques_reales": copy.deepcopy(base.get("bloques_reales", {})),
        "docentes": docs,
        "asignaturas": asigs,
        "salones": sals,
        "preferencias_docentes": prefs,
        "asignaciones": [],
        "asignaciones_manual": manual,
    }


def _construir_i4(i2: dict) -> dict:
    """I4: escenario de cambio real sobre I2 ('ROBERTO ya no puede los miércoles')."""
    base = copy.deepcopy(i2)
    base["id"] = "I4"
    base["nombre"] = "Escenario de Cambio Real (ROBERTO sin miércoles · ITIID 7.º)"
    base["descripcion"] = (
        "Partiendo del horario optimizado de I2 (7.º cuatrimestre real de 20263 PlaneaciónITIAula.xlsx), "
        "el docente ROBERTO deja de poder los miércoles; reprogramar moviendo lo menos posible."
    )
    orig = r2_cpsat.resolver(
        copy.deepcopy(i2),
        escenario="C",
        limite_seg=10.0,
        restricciones=[{"tipo": "prefiere", "docente": "ROBERTO", "dias": [3], "inicio": "07:00", "fin": "11:00"}],
    )
    base["asignaciones"] = orig
    base["pedido_cambio"] = "El docente ROBERTO no puede los miércoles"
    base["restricciones"] = [
        {"tipo": "no_disponible", "docente": "ROBERTO", "dias": [3], "inicio": "00:00", "fin": "24:00"}
    ]
    return base


def _construir_preferencias(i2: dict) -> dict:
    """Dataset anotado en español basado en docentes, materias y aulas reales del Excel 2026-3."""
    asig_ia = next((a["id"] for a in i2["asignaturas"] if "INTELIGENCIA" in a["nombre"].upper()), i2["asignaturas"][0]["id"])
    return {
        "descripcion": "Preferencias en español basadas en docentes y grupos reales de 20263 PlaneaciónITIAula.xlsx para medir Precisión, Recall y F1 (R5).",
        "casos": [
            {
                "id": "PREF-01",
                "texto": "El docente ROBERTO no puede los miércoles en todo el día.",
                "referencia": [{"tipo": "no_disponible", "docente": "ROBERTO", "dias": [3], "inicio": "00:00", "fin": "24:00"}],
            },
            {
                "id": "PREF-02",
                "texto": "El docente AVILES prefiere dar clases lunes y martes de 08:00 a 12:00.",
                "referencia": [{"tipo": "prefiere", "docente": "AVILES", "dias": [1, 2], "inicio": "08:00", "fin": "12:00"}],
            },
            {
                "id": "PREF-03",
                "texto": "El docente JORGE no está disponible los viernes de 12:00 a 15:00.",
                "referencia": [{"tipo": "no_disponible", "docente": "JORGE", "dias": [5], "inicio": "12:00", "fin": "15:00"}],
            },
            {
                "id": "PREF-04",
                "texto": f"Para la asignatura {asig_ia} se prefiere usar el salón A-ITIID-7-1 los lunes y miércoles de 08:00 a 12:00.",
                "referencia": [
                    {"tipo": "prefiere", "asignatura": asig_ia, "dias": [1, 3], "inicio": "08:00", "fin": "12:00"},
                    {"tipo": "prefiere", "salon": "A-ITIID-7-1", "dias": [1, 3], "inicio": "08:00", "fin": "12:00"},
                ],
            },
            {
                "id": "PREF-05",
                "texto": "El aula A-ITIID-7-2 no está disponible los martes de 11:00 a 14:00 por mantenimiento.",
                "referencia": [{"tipo": "no_disponible", "salon": "A-ITIID-7-2", "dias": [2], "inicio": "11:00", "fin": "14:00"}],
            },
            {
                "id": "PREF-06",
                "texto": "El docente HIRAM prefiere los jueves de 11:00 a 14:00 y no puede los martes todo el día.",
                "referencia": [
                    {"tipo": "prefiere", "docente": "HIRAM", "dias": [4], "inicio": "11:00", "fin": "14:00"},
                    {"tipo": "no_disponible", "docente": "HIRAM", "dias": [2], "inicio": "00:00", "fin": "24:00"},
                ],
            },
            {
                "id": "PREF-07",
                "texto": "El docente SAID no puede lunes ni jueves de 07:00 a 09:00.",
                "referencia": [{"tipo": "no_disponible", "docente": "SAID", "dias": [1, 4], "inicio": "07:00", "fin": "09:00"}],
            },
            {
                "id": "PREF-08",
                "texto": "El aula A-ITIID-7-1 se prefiere de lunes a viernes de 07:00 a 13:00.",
                "referencia": [{"tipo": "prefiere", "salon": "A-ITIID-7-1", "dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "13:00"}],
            },
        ],
    }


def _franjas_a_texto(franjas: list[dict]) -> str:
    mapa = {1: "L", 2: "M", 3: "X", 4: "J", 5: "V", 6: "S", 7: "D"}
    partes = []
    for f in franjas:
        dias = f["dias"]
        d_txt = "L-V" if dias == [1, 2, 3, 4, 5] else ",".join(mapa[d] for d in dias)
        partes.append(f"{d_txt} {f['inicio']}-{f['fin']}")
    return "; ".join(partes)


def _exportar_excel_de_instancia(paq: dict, ruta: Path) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(ruta, engine="openpyxl") as w:
        pd.DataFrame(
            [{"id": d["id"], "nombre": d["nombre"], "franjas": _franjas_a_texto(d["franjas"])} for d in paq["docentes"]]
        ).to_excel(w, sheet_name="docentes", index=False)
        pd.DataFrame(
            [
                {
                    "id": a["id"],
                    "nombre": a["nombre"],
                    "horas_semanales": a["horas_semanales"],
                    "franjas": _franjas_a_texto(a["franjas"]),
                    "docentes": ",".join(a.get("docentes", [])),
                    "grupo": a.get("grupo", ""),
                }
                for a in paq["asignaturas"]
            ]
        ).to_excel(w, sheet_name="asignaturas", index=False)
        pd.DataFrame(
            [
                {
                    "id": s["id"],
                    "nombre": s["nombre"],
                    "capacidad": s["capacidad"],
                    "franjas": _franjas_a_texto(s["franjas"]),
                }
                for s in paq["salones"]
            ]
        ).to_excel(w, sheet_name="salones", index=False)


def generar_todo() -> None:
    if not EXCEL_REAL.exists():
        raise FileNotFoundError(f"No se encontró el libro real requerido: {EXCEL_REAL}")

    i5 = procesar_excel(EXCEL_REAL, None)
    i1 = _construir_i1()
    i2 = _subconjunto_grupos(
        i5,
        {"ITIID 7-1", "ITIID 7-2"},
        "I2",
        "ITIID 7.º Cuatrimestre Real (7-1 y 7-2 · 2026-3)",
        "Grupos reales ITIID 7-1 y 7-2 extraídos de 20263 PlaneaciónITIAula.xlsx con su horario manual de referencia (hoja Horario).",
    )
    i3 = _subconjunto_grupos(
        i5,
        {"ITIID 1-1", "ITIID 1-2", "ITIID 1-3", "ITIID 3-1", "ITIID 4-1", "ITIID 4-2", "ITIID 4-3", "ITIID 7-1", "ITIID 7-2"},
        "I3",
        "ITIID Cuatrimestres Regulares 2026-3 (1.º, 3.º, 4.º y 7.º)",
        "Los 9 grupos regulares de ITIID extraídos de 20263 PlaneaciónITIAula.xlsx con disponibilidades reales (MI/DC/inglés) y hoja Horario como referencia.",
    )
    i4 = _construir_i4(i2)

    for nombre, paq in (
        ("I1_itc2007.json", i1),
        ("I2_itiid_cuatrimestre.json", i2),
        ("I3_itiid_completo.json", i3),
        ("I4_cambio.json", i4),
        ("I5_planeacion_20263.json", i5),
    ):
        guardar_paquete(paq, INST_DIR / nombre)
        adv = revisar_faltantes(paq)
        assert not adv, f"Advertencias en {nombre}: {adv}"
        if paq.get("asignaciones_manual"):
            rep = validar({**paq, "asignaciones": paq["asignaciones_manual"]})
            assert rep["valido"], f"Manual inválido en {nombre}: {rep}"

    guardar_paquete(_construir_preferencias(i2), DATA_DIR / "preferencias_ejemplo.json")
    _exportar_excel_de_instancia(i2, DATA_DIR / "plantilla_itiid.xlsx")
    print("Instancias I1..I5, preferencias_ejemplo.json y plantilla_itiid.xlsx generadas desde 20263 PlaneaciónITIAula.xlsx.")


if __name__ == "__main__":
    generar_todo()
