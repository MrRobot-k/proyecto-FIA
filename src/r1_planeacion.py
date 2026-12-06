"""R1 · Adaptador del libro real de planeación ITI (hojas Matriz y Disponibilidad).

El Excel institucional no trae hojas `docentes`/`asignaturas`/`salones`, así que
este módulo lo traduce al mismo contrato del Kit Común:

* `Matriz`: una fila por materia con sus horas semanales y el docente asignado.
* `DisponibilidadProfeores`: ventana horaria declarada por docente (fila 1).
* Aulas: una por grupo; cada materia queda restringida a su aula (`salones`).

Las materias sin docente (p. ej. Inglés, que se agenda en otra hoja) se omiten
y se reportan en `advertencias`.
"""
from __future__ import annotations

import re
import unicodedata

import pandas as pd

FRANJA_COMPLETA = [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "18:00"}]
HORA_MIN, HORA_MAX = 7, 18


def _texto(valor) -> str:
    return " ".join(str(valor).split()) if pd.notna(valor) else ""


def _norm(valor) -> str:
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFKD", _texto(valor)) if not unicodedata.combining(c)
    )
    return sin_acentos.upper()


def _slug(valor) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", _norm(valor)).strip("-")


def _hojas_por_nombre(hojas: dict) -> dict[str, pd.DataFrame]:
    return {str(n).strip().lower(): df for n, df in hojas.items()}


def es_planeacion(hojas: dict) -> bool:
    """¿El libro es el de planeación ITI (Matriz + DisponibilidadProfeores)?"""
    claves = set(_hojas_por_nombre(hojas))
    return "matriz" in claves and (
        "disponibilidadprofeores" in claves or "disponibilidadprofesores" in claves
    )


# ------------------------------------------------------------------ docentes
def _ventana(texto) -> list[dict]:
    """'7:00 - 8:50' -> franja L-V 07:00-09:00. 'Variado' o vacío -> L-V completo."""
    horas = re.findall(r"(\d{1,2})[:.](\d{2})", _texto(texto))
    if len(horas) < 2:
        return [dict(f) for f in FRANJA_COMPLETA]
    h0 = max(HORA_MIN, min(HORA_MAX - 1, int(horas[0][0])))
    h1 = int(horas[-1][0]) + (1 if int(horas[-1][1]) else 0)
    h1 = max(h0 + 1, min(HORA_MAX, h1))
    return [{"dias": [1, 2, 3, 4, 5], "inicio": f"{h0:02d}:00", "fin": f"{h1:02d}:00"}]


def _ventanas(disp: pd.DataFrame) -> dict[str, list[dict]]:
    salida: dict[str, list[dict]] = {}
    for c in range(disp.shape[1]):
        nombre = _texto(disp.iat[0, c])
        if nombre:
            salida[_norm(nombre)] = _ventana(disp.iat[1, c])
    return salida


def _ventana_de(nombre: str, ventanas: dict[str, list[dict]]) -> list[dict]:
    clave = _norm(nombre)
    if clave in ventanas:
        return ventanas[clave]
    # Coincidencia por token: 'Dr. Jorge ...' -> 'JORGE'
    tokens = set(clave.split())
    for candidato, franjas in ventanas.items():
        if tokens & set(candidato.split()):
            return franjas
    return [dict(f) for f in FRANJA_COMPLETA]


# --------------------------------------------------------------- asignaturas
def _matriz(matriz: pd.DataFrame) -> list[tuple[str, str, int, list[str]]]:
    """-> [(grupo, materia, horas, [docentes])] de las filas con docente asignado."""
    cabecera = next(
        (r for r in range(min(10, matriz.shape[0])) if any(_norm(v) == "GRUPOS" for v in matriz.iloc[r])),
        4,
    )
    col_fin = next(
        (c for c in range(matriz.shape[1]) if _norm(matriz.iat[cabecera, c]).startswith("¿HORARIO")),
        matriz.shape[1] - 1,
    )
    docentes = {
        c: _texto(matriz.iat[cabecera, c])
        for c in range(col_fin + 1, matriz.shape[1])
        if _texto(matriz.iat[cabecera, c])
    }
    filas: list[tuple[str, str, int, list[str]]] = []
    grupo = ""
    for r in range(cabecera + 1, matriz.shape[0]):
        nombre = _texto(matriz.iat[r, 0])
        if not nombre:
            continue
        cabecera_grupo = _norm(nombre)
        if cabecera_grupo.startswith("ITIID"):
            grupo = re.sub(r"\s*\(.*\)\s*$", "", nombre).strip()
            continue
        if cabecera_grupo.startswith(("INMERSI", "ITI ")):
            grupo = ""
            continue
        horas = matriz.iat[r, 3] if pd.notna(matriz.iat[r, 3]) else matriz.iat[r, 4]
        if not grupo or pd.isna(horas):
            continue
        asignados = [
            d for c, d in docentes.items() if pd.notna(matriz.iat[r, c]) and matriz.iat[r, c]
        ]
        filas.append((grupo, nombre, int(float(horas)), asignados))
    return filas


def convertir(hojas: dict) -> dict:
    """Libro de planeación -> datos base del Kit Común (sin asignaciones)."""
    por_nombre = _hojas_por_nombre(hojas)
    disp = por_nombre.get("disponibilidadprofeores")
    if disp is None:
        disp = por_nombre["disponibilidadprofesores"]
    ventanas = _ventanas(disp)
    filas = _matriz(por_nombre["matriz"])

    docentes: dict[str, dict] = {}
    asignaturas: list[dict] = []
    omitidas: list[str] = []
    salones: list[dict] = []
    aulas_por_grupo: dict[str, str] = {}

    for grupo, materia, horas, nombres in filas:
        if not nombres:
            omitidas.append(f"{grupo}: {materia} ({horas} h) sin docente asignado en la Matriz")
            continue
        if grupo not in aulas_por_grupo:
            aula = f"A-{_slug(grupo)}"
            aulas_por_grupo[grupo] = aula
            salones.append(
                {
                    "id": aula,
                    "nombre": f"Aula {grupo}",
                    "capacidad": 40,
                    "franjas": [dict(f) for f in FRANJA_COMPLETA],
                }
            )
        for nombre in nombres:
            did = _slug(nombre)
            docentes.setdefault(
                did,
                {"id": did, "nombre": nombre, "franjas": _ventana_de(nombre, ventanas)},
            )
        asignaturas.append(
            {
                "id": f"{_slug(grupo)}-{len(asignaturas) + 1:02d}",
                "nombre": materia,
                "horas_semanales": horas,
                "docentes": [_slug(n) for n in nombres],
                "grupo": grupo,
                "salones": [aulas_por_grupo[grupo]],
                "franjas": [dict(f) for f in FRANJA_COMPLETA],
            }
        )

    return {
        "id": "I5",
        "nombre": "Planeación ITI Aula 2026-3",
        "descripcion": (
            f"Generada desde el libro de planeación: {len(aulas_por_grupo)} grupos, "
            f"{len(asignaturas)} materias con docente, {len(docentes)} docentes."
        ),
        "docentes": [docentes[k] for k in sorted(docentes)],
        "asignaturas": asignaturas,
        "salones": salones,
        "advertencias": omitidas,
    }
