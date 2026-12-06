"""Genera las instancias oficiales (I1..I4), plantilla Excel y dataset de preferencias R5."""
from __future__ import annotations

import copy
from pathlib import Path

import pandas as pd

from kit_comun import guardar_paquete
from r1_data import revisar_faltantes
import r2_cpsat
from validador import validar

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
INST_DIR = DATA_DIR / "instancias"


def _construir_i1() -> dict:
    """I1: instancia estilo ITC-2007 adaptada al JSON del Kit Común."""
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


def _construir_i2() -> dict:
    """I2: 7.º cuatrimestre ITIID (periodo cerrado anonimizado) + horario manual de referencia."""
    asigs_manual = [
        # Horario manual realista con algunos huecos para comparar contra optimizadores
        {"asignatura": "FIA-701", "docente": "D01", "salon": "LAB-IA", "dia": 1, "inicio": "07:00"},
        {"asignatura": "FIA-701", "docente": "D01", "salon": "LAB-IA", "dia": 1, "inicio": "09:00"},
        {"asignatura": "FIA-701", "docente": "D01", "salon": "LAB-IA", "dia": 3, "inicio": "07:00"},
        {"asignatura": "FIA-701", "docente": "D01", "salon": "LAB-IA", "dia": 3, "inicio": "09:00"},
        {"asignatura": "ISW-702", "docente": "D02", "salon": "A-101", "dia": 1, "inicio": "10:00"},
        {"asignatura": "ISW-702", "docente": "D02", "salon": "A-101", "dia": 2, "inicio": "07:00"},
        {"asignatura": "ISW-702", "docente": "D02", "salon": "A-101", "dia": 2, "inicio": "09:00"},
        {"asignatura": "ISW-702", "docente": "D02", "salon": "A-101", "dia": 4, "inicio": "08:00"},
        {"asignatura": "BDA-703", "docente": "D03", "salon": "LAB-IA", "dia": 2, "inicio": "10:00"},
        {"asignatura": "BDA-703", "docente": "D03", "salon": "LAB-IA", "dia": 2, "inicio": "12:00"},
        {"asignatura": "BDA-703", "docente": "D03", "salon": "LAB-IA", "dia": 4, "inicio": "10:00"},
        {"asignatura": "BDA-703", "docente": "D03", "salon": "LAB-IA", "dia": 4, "inicio": "11:00"},
        {"asignatura": "SEG-704", "docente": "D04", "salon": "A-102", "dia": 1, "inicio": "12:00"},
        {"asignatura": "SEG-704", "docente": "D04", "salon": "A-102", "dia": 3, "inicio": "11:00"},
        {"asignatura": "SEG-704", "docente": "D04", "salon": "A-102", "dia": 5, "inicio": "08:00"},
        {"asignatura": "SEG-704", "docente": "D04", "salon": "A-102", "dia": 5, "inicio": "10:00"},
        {"asignatura": "MOV-705", "docente": "D01", "salon": "A-101", "dia": 4, "inicio": "09:00"},
        {"asignatura": "MOV-705", "docente": "D01", "salon": "A-101", "dia": 4, "inicio": "12:00"},
        {"asignatura": "MOV-705", "docente": "D01", "salon": "A-101", "dia": 5, "inicio": "09:00"},
        {"asignatura": "ETI-706", "docente": "D05", "salon": "A-102", "dia": 2, "inicio": "11:00"},
        {"asignatura": "ETI-706", "docente": "D05", "salon": "A-102", "dia": 5, "inicio": "11:00"},
    ]
    return {
        "version": "1.0",
        "id": "I2",
        "nombre": "ITIID 7.º Cuatrimestre (Periodo Cerrado)",
        "descripcion": "Caso pequeño anonimizado de un cuatrimestre de ITIID con horario manual de referencia.",
        "docentes": [
            {"id": "D01", "nombre": "Docente 01 (IA/Móvil)", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "14:00"}]},
            {"id": "D02", "nombre": "Docente 02 (Ing. Software)", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "14:00"}]},
            {"id": "D03", "nombre": "Docente 03 (Datos)", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "15:00"}]},
            {"id": "D04", "nombre": "Docente 04 (Seguridad)", "franjas": [{"dias": [1, 3, 4, 5], "inicio": "07:00", "fin": "14:00"}]},
            {"id": "D05", "nombre": "Docente 05 (Habilidades/Ética)", "franjas": [{"dias": [2, 3, 5], "inicio": "09:00", "fin": "14:00"}]},
        ],
        "asignaturas": [
            {"id": "FIA-701", "nombre": "Fundamentos de Inteligencia Artificial", "horas_semanales": 4, "docentes": ["D01"], "grupo": "ITIID-7A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "14:00"}]},
            {"id": "ISW-702", "nombre": "Ingeniería de Software", "horas_semanales": 4, "docentes": ["D02"], "grupo": "ITIID-7A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "14:00"}]},
            {"id": "BDA-703", "nombre": "Bases de Datos Avanzadas", "horas_semanales": 4, "docentes": ["D03"], "grupo": "ITIID-7A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "14:00"}]},
            {"id": "SEG-704", "nombre": "Seguridad Informática", "horas_semanales": 4, "docentes": ["D04"], "grupo": "ITIID-7A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "14:00"}]},
            {"id": "MOV-705", "nombre": "Desarrollo de Aplicaciones Móviles", "horas_semanales": 3, "docentes": ["D01"], "grupo": "ITIID-7A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "14:00"}]},
            {"id": "ETI-706", "nombre": "Ética Profesional en TI", "horas_semanales": 2, "docentes": ["D05"], "grupo": "ITIID-7A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "14:00"}]},
        ],
        "salones": [
            {"id": "A-101", "nombre": "Aula A-101", "capacidad": 35, "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "16:00"}]},
            {"id": "A-102", "nombre": "Aula A-102", "capacidad": 35, "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "16:00"}]},
            {"id": "LAB-IA", "nombre": "Laboratorio de Cómputo e IA", "capacidad": 30, "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "16:00"}]},
        ],
        "asignaciones": [],
        "asignaciones_manual": asigs_manual,
    }


def _construir_i3() -> dict:
    """I3: programa completo ITIID (1.º, 4.º y 7.º) con recursos compartidos bloqueados."""
    paq = {
        "version": "1.0",
        "id": "I3",
        "nombre": "ITIID Programa Completo (Recursos Compartidos)",
        "descripcion": "Cuatrimestres 1.º, 4.º y 7.º de ITIID con franjas ya ocupadas de docentes y laboratorios compartidos.",
        "docentes": [
            # D01 compartido con otro programa (bloqueado martes 11-14)
            {"id": "D01", "nombre": "Docente 01 (ITIID-IA)", "franjas": [{"dias": [1, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}, {"dias": [2], "inicio": "07:00", "fin": "11:00"}]},
            {"id": "D02", "nombre": "Docente 02 (ITIID-SW)", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            # D03 compartido con Posgrado (bloqueado jueves 09-12)
            {"id": "D03", "nombre": "Docente 03 (ITIID-BD)", "franjas": [{"dias": [1, 2, 3, 5], "inicio": "07:00", "fin": "15:00"}, {"dias": [4], "inicio": "12:00", "fin": "16:00"}]},
            {"id": "D04", "nombre": "Docente 04 (ITIID-SEG)", "franjas": [{"dias": [1, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            {"id": "D05", "nombre": "Docente 05 (Común-Ética)", "franjas": [{"dias": [1, 2, 3, 5], "inicio": "08:00", "fin": "14:00"}]},
            # D06 compartido con Mecatrónica (bloqueado lunes 07-10)
            {"id": "D06", "nombre": "Docente 06 (Común-Mate)", "franjas": [{"dias": [2, 3, 4, 5], "inicio": "07:00", "fin": "14:00"}, {"dias": [1], "inicio": "10:00", "fin": "15:00"}]},
            {"id": "D07", "nombre": "Docente 07 (ITIID-Prog)", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            {"id": "D08", "nombre": "Docente 08 (ITIID-Redes)", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "08:00", "fin": "16:00"}]},
            {"id": "D09", "nombre": "Docente 09 (ITIID-Web)", "franjas": [{"dias": [1, 2, 4, 5], "inicio": "08:00", "fin": "15:00"}]},
        ],
        "asignaturas": [
            # 1.º Cuatrimestre
            {"id": "MAT-101", "nombre": "Álgebra Lineal", "horas_semanales": 4, "docentes": ["D06"], "grupo": "ITIID-1A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            {"id": "PRG-102", "nombre": "Fundamentos de Programación", "horas_semanales": 5, "docentes": ["D07"], "grupo": "ITIID-1A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            {"id": "INT-103", "nombre": "Introducción a las TI", "horas_semanales": 3, "docentes": ["D05", "D07"], "grupo": "ITIID-1A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            {"id": "ING-104", "nombre": "Inglés I", "horas_semanales": 3, "docentes": ["D05"], "grupo": "ITIID-1A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            # 4.º Cuatrimestre
            {"id": "EST-401", "nombre": "Estructuras de Datos", "horas_semanales": 4, "docentes": ["D07"], "grupo": "ITIID-4A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            {"id": "RED-402", "nombre": "Redes de Computadoras", "horas_semanales": 4, "docentes": ["D08"], "grupo": "ITIID-4A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            {"id": "WEB-403", "nombre": "Programación Web", "horas_semanales": 4, "docentes": ["D09"], "grupo": "ITIID-4A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            {"id": "PRB-404", "nombre": "Probabilidad y Estadística", "horas_semanales": 3, "docentes": ["D06"], "grupo": "ITIID-4A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            # 7.º Cuatrimestre
            {"id": "FIA-701", "nombre": "Fundamentos de Inteligencia Artificial", "horas_semanales": 4, "docentes": ["D01"], "grupo": "ITIID-7A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            {"id": "ISW-702", "nombre": "Ingeniería de Software", "horas_semanales": 4, "docentes": ["D02"], "grupo": "ITIID-7A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            {"id": "BDA-703", "nombre": "Bases de Datos Avanzadas", "horas_semanales": 4, "docentes": ["D03"], "grupo": "ITIID-7A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
            {"id": "SEG-704", "nombre": "Seguridad Informática", "horas_semanales": 4, "docentes": ["D04"], "grupo": "ITIID-7A", "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "15:00"}]},
        ],
        "salones": [
            {"id": "A-101", "nombre": "Aula A-101", "capacidad": 35, "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "16:00"}]},
            {"id": "A-102", "nombre": "Aula A-102", "capacidad": 35, "franjas": [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "16:00"}]},
            {"id": "A-103", "nombre": "Aula A-103 (Compartida)", "capacidad": 35, "franjas": [{"dias": [1, 2, 4, 5], "inicio": "07:00", "fin": "16:00"}, {"dias": [3], "inicio": "10:00", "fin": "16:00"}]},
            # Labs compartidos con otras ingenierías (franjas ocupadas)
            {"id": "LAB-IA", "nombre": "Lab. Cómputo e IA (Compartido)", "capacidad": 30, "franjas": [{"dias": [1, 3, 4, 5], "inicio": "07:00", "fin": "16:00"}, {"dias": [2], "inicio": "07:00", "fin": "11:00"}, {"dias": [2], "inicio": "14:00", "fin": "16:00"}]},
            {"id": "LAB-RED", "nombre": "Lab. Redes y Sistemas (Compartido)", "capacidad": 30, "franjas": [{"dias": [1, 2, 3, 5], "inicio": "07:00", "fin": "16:00"}, {"dias": [4], "inicio": "12:00", "fin": "16:00"}]},
        ],
        "asignaciones": [],
    }
    # Generar un horario manual de referencia válido pero subóptimo (peor escenario B/C)
    # usando búsqueda local breve con pocas iteraciones para simular armado manual
    import random
    from kit_comun import candidatos
    import r4_busqueda_local

    dom = candidatos(paq)
    cohortes = {a["id"]: a["grupo"] for a in paq["asignaturas"]}
    rng = random.Random(7)
    sol = r4_busqueda_local.backtracking_mrv(paq, dom, rng, cohortes=cohortes)
    if sol is None:
        sol = r4_busqueda_local.reparar(r4_busqueda_local.constructiva(paq, dom, rng, cohortes), dom, rng, cohortes)
    paq["asignaciones_manual"] = sorted(sol.values(), key=lambda c: (c["dia"], c["inicio"], c["asignatura"]))
    return paq


def _construir_i4(i2: dict) -> dict:
    """I4: escenario de cambio sobre I2 ('el docente D01 ya no puede los miércoles')."""
    base = copy.deepcopy(i2)
    base.pop("asignaciones_manual", None)
    base["id"] = "I4"
    base["nombre"] = "Escenario de Cambio (Docente D01 sin miércoles)"
    base["descripcion"] = "Partiendo del horario óptimo de I2, el docente D01 deja de poder los miércoles; reprogramar moviendo lo menos posible."
    # Horario original óptimo sobre I2 (con sesiones de D01 el miércoles para probar el cambio)
    orig = r2_cpsat.resolver(
        copy.deepcopy(i2),
        escenario="C",
        limite_seg=10.0,
        restricciones=[{"tipo": "prefiere", "docente": "D01", "dias": [3], "inicio": "07:00", "fin": "14:00"}],
    )
    base["asignaciones"] = orig
    base["pedido_cambio"] = "El docente D01 no puede los miércoles"
    base["restricciones"] = [
        {"tipo": "no_disponible", "docente": "D01", "dias": [3], "inicio": "00:00", "fin": "24:00"}
    ]
    return base


def _construir_preferencias() -> dict:
    """Dataset anotado de preferencias docentes en español para evaluar F1 de R5."""
    return {
        "descripcion": "Preferencias docentes anonimizadas de ITIID anotadas por el equipo para medir Precisión, Recall y F1 (R5).",
        "casos": [
            {
                "id": "PREF-01",
                "texto": "El docente D01 no puede los miércoles en todo el día.",
                "referencia": [{"tipo": "no_disponible", "docente": "D01", "dias": [3], "inicio": "00:00", "fin": "24:00"}],
            },
            {
                "id": "PREF-02",
                "texto": "El docente D02 prefiere dar clases lunes y martes de 07:00 a 11:00.",
                "referencia": [{"tipo": "prefiere", "docente": "D02", "dias": [1, 2], "inicio": "07:00", "fin": "11:00"}],
            },
            {
                "id": "PREF-03",
                "texto": "El docente D03 no está disponible los viernes de 12:00 a 15:00.",
                "referencia": [{"tipo": "no_disponible", "docente": "D03", "dias": [5], "inicio": "12:00", "fin": "15:00"}],
            },
            {
                "id": "PREF-04",
                "texto": "Para la asignatura FIA-701 se prefiere usar el salón LAB-IA los lunes y miércoles de 08:00 a 12:00.",
                "referencia": [
                    {"tipo": "prefiere", "asignatura": "FIA-701", "dias": [1, 3], "inicio": "08:00", "fin": "12:00"},
                    {"tipo": "prefiere", "salon": "LAB-IA", "dias": [1, 3], "inicio": "08:00", "fin": "12:00"},
                ],
            },
            {
                "id": "PREF-05",
                "texto": "El laboratorio LAB-IA no está disponible los martes de 11:00 a 14:00 por mantenimiento.",
                "referencia": [{"tipo": "no_disponible", "salon": "LAB-IA", "dias": [2], "inicio": "11:00", "fin": "14:00"}],
            },
            {
                "id": "PREF-06",
                "texto": "El docente D04 prefiere los jueves de 09:00 a 13:00 y no puede los martes todo el día.",
                "referencia": [
                    {"tipo": "prefiere", "docente": "D04", "dias": [4], "inicio": "09:00", "fin": "13:00"},
                    {"tipo": "no_disponible", "docente": "D04", "dias": [2], "inicio": "00:00", "fin": "24:00"},
                ],
            },
            {
                "id": "PREF-07",
                "texto": "El docente D05 no puede lunes ni jueves de 07:00 a 09:00.",
                "referencia": [{"tipo": "no_disponible", "docente": "D05", "dias": [1, 4], "inicio": "07:00", "fin": "09:00"}],
            },
            {
                "id": "PREF-08",
                "texto": "El aula A-101 se prefiere de lunes a viernes de 07:00 a 13:00.",
                "referencia": [{"tipo": "prefiere", "salon": "A-101", "dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "13:00"}],
            },
        ],
    }


def _franjas_a_texto(franjas: list[dict]) -> str:
    mapa = {1: "L", 2: "M", 3: "X", 4: "J", 5: "V", 6: "S", 7: "D"}
    partes = []
    for f in franjas:
        dias = f["dias"]
        if dias == [1, 2, 3, 4, 5]:
            d_txt = "L-V"
        else:
            d_txt = ",".join(mapa[d] for d in dias)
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
    i1 = _construir_i1()
    i2 = _construir_i2()
    i3 = _construir_i3()
    i4 = _construir_i4(i2)

    for nombre, paq in (
        ("I1_itc2007.json", i1),
        ("I2_itiid_cuatrimestre.json", i2),
        ("I3_itiid_completo.json", i3),
        ("I4_cambio.json", i4),
    ):
        guardar_paquete(paq, INST_DIR / nombre)
        adv = revisar_faltantes(paq)
        assert not adv, f"Advertencias en {nombre}: {adv}"
        if paq.get("asignaciones_manual"):
            rep = validar({**paq, "asignaciones": paq["asignaciones_manual"]})
            assert rep["valido"], f"Manual inválido en {nombre}: {rep}"

    guardar_paquete(_construir_preferencias(), DATA_DIR / "preferencias_ejemplo.json")
    _exportar_excel_de_instancia(i2, DATA_DIR / "plantilla_itiid.xlsx")
    print("Instancias I1..I4, preferencias_ejemplo.json y plantilla_itiid.xlsx generadas y validadas.")


if __name__ == "__main__":
    generar_todo()
