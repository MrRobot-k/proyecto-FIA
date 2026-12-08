"""R1 · Adaptador completo del libro real de planeación ITIID (`20263 PlaneaciónITIAula.xlsx`).

Traduce las hojas institucionales al contrato oficial del Kit Común sin modificar
`kit_comun.py` ni `validador.py`:

* `Matriz `: grupos (Inmersión y 1-1 .. 7-2), materias, horas semanales, alumnos estimados y docentes.
* `DisponibilidadProfeores`: disponibilidad real celda por celda (colores verde/grupos ITIID
  disponibles; rojo/salmón/MI/DC bloqueados).
* `Franjas inglés ` y `Horario`: bloques de inglés por grupo excluidos de las franjas de
  asignaturas para evitar empalmes, más el **horario manual de referencia** (`asignaciones_manual`)
  extraído directamente de la hoja `Horario`.
* `AsignaturasxDocente`: prioridades declaradas por docente (metadata auxiliar).
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import openpyxl
import pandas as pd

HORA_MIN, HORA_MAX = 7, 18
FRANJA_COMPLETA = [{"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "18:00"}]

# Equivalencia biyectiva entre los bloques reales de 55 min de la UPV y la rejilla HH:00 del Kit Común
BLOQUES_REALES = {
    "07:00": "07:00-07:55",
    "08:00": "07:55-08:50",
    "09:00": "08:50-09:45",
    "10:00": "09:45-10:40",
    "11:00": "11:10-12:05",
    "12:00": "12:05-13:00",
    "13:00": "13:00-13:55",
    "14:00": "14:00-14:55",
    "15:00": "14:55-15:50",
    "16:00": "15:50-16:45",
    "17:00": "16:45-17:40",
}

# Mapeo fila -> hora entera HH:00 en DisponibilidadProfeores (top) y Horario
_FILAS_HORA_DISP = {4: 7, 5: 8, 6: 9, 7: 10, 9: 11, 10: 12, 11: 13, 13: 14, 14: 15, 15: 16, 16: 17}
_FILAS_HORA_HOR = {4: 7, 5: 8, 6: 9, 7: 10, 9: 11, 10: 12, 11: 13, 12: 14, 13: 15, 14: 16, 15: 17}

_COLORES_BLOQUEADOS = {"FF9981", "FF5353", "FF552D", "FF9F9F"}
_COLORES_DISPONIBLES = {"A5F9A7"}

_ALIAS_DOCENTE = {
    "JANETH": "JAMETH",
    "MTRO RAMIRO": "RAMIRO MARTINEZ JARAMILLO",
    "RAMIRO": "RAMIRO MARTINEZ JARAMILLO",
    "DR JORGE A HERTNANDEZ ALMAZAN": "JORGE",
    "DR HECTOR H AVILES ARRIAGA": "AVILES",
    "DR HIRAM HERRERA RIVAS": "HIRAM",
    "DR JOSE F LOPEZ LUNA": "FIDE",
}


def _texto(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and pd.isna(valor):
        return ""
    return " ".join(str(valor).split())


def _norm(valor) -> str:
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFKD", _texto(valor)) if not unicodedata.combining(c)
    )
    return sin_acentos.upper()


def _slug(valor: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", _norm(valor)).strip("-")


def _canon_doc_id(nombre: str) -> str:
    clave = re.sub(r"[^A-Z0-9 ]+", " ", _norm(nombre))
    clave = " ".join(clave.split())
    clave = _ALIAS_DOCENTE.get(clave, clave)
    return _slug(clave)


def _canon_grupo(nombre: str) -> str:
    n = _norm(nombre)
    if "INMER" in n or "INNMER" in n:
        return "Inmersión"
    m = re.search(r"ITIID\s*(\d+\s*-\s*\d+)", n)
    if m:
        num = m.group(1).replace(" ", "")
        return f"ITIID {num}"
    return re.sub(r"\s*\(.*\)\s*$", "", _texto(nombre)).strip()


def _hojas_por_nombre(hojas: dict) -> dict[str, pd.DataFrame]:
    return {str(n).strip().lower(): df for n, df in hojas.items()}


def es_planeacion(hojas: dict) -> bool:
    """¿El libro es el de planeación ITI (Matriz + DisponibilidadProfeores)?"""
    claves = set(_hojas_por_nombre(hojas))
    return "matriz" in claves and (
        "disponibilidadprofeores" in claves or "disponibilidadprofesores" in claves
    )


def _horas_a_franjas(horas_por_dia: dict[int, set[int]]) -> list[dict]:
    """Compacta {dia: {horas}} -> lista minimalista de franjas Kit Común."""
    por_intervalo: dict[tuple[str, str], list[int]] = {}
    for dia in sorted(horas_por_dia):
        hs = sorted(horas_por_dia[dia])
        if not hs:
            continue
        ini = fin = hs[0]
        for h in hs[1:]:
            if h == fin + 1:
                fin = h
            else:
                por_intervalo.setdefault((f"{ini:02d}:00", f"{fin + 1:02d}:00"), []).append(dia)
                ini = fin = h
        por_intervalo.setdefault((f"{ini:02d}:00", f"{fin + 1:02d}:00"), []).append(dia)
    franjas = [
        {"dias": sorted(dias), "inicio": ini, "fin": fin}
        for (ini, fin), dias in sorted(por_intervalo.items(), key=lambda x: (x[1], x[0]))
    ]
    return franjas or [dict(f) for f in FRANJA_COMPLETA]


def _extraer_disponibilidad_wb(wb: openpyxl.Workbook) -> dict[str, dict[int, set[int]]]:
    """Lee la hoja DisponibilidadProfeores preservando colores y valores por día/hora."""
    nombre_hoja = next(
        (n for n in wb.sheetnames if n.strip().lower() in ("disponibilidadprofeores", "disponibilidadprofesores")),
        None,
    )
    if not nombre_hoja:
        return {}
    ws = wb[nombre_hoja]
    disp: dict[str, dict[int, set[int]]] = {}

    for c in range(1, ws.max_column + 1):
        nombre = _texto(ws.cell(1, c).value)
        if not nombre:
            continue
        if _norm(ws.cell(3, c).value) != "L":
            continue
        did = _canon_doc_id(nombre)
        horas_dia: dict[int, set[int]] = {d: set() for d in range(1, 6)}
        for r, hora in _FILAS_HORA_DISP.items():
            for d in range(1, 6):
                celda = ws.cell(r, c + d - 1)
                val = _norm(celda.value)
                rgb = ""
                if celda.fill and celda.fill.fill_type == "solid" and celda.fill.fgColor:
                    rgb = str(celda.fill.fgColor.rgb or "")
                rgb6 = rgb[-6:].upper() if len(rgb) >= 6 else ""

                if val in ("MI", "DC") or rgb6 in _COLORES_BLOQUEADOS:
                    continue
                if rgb6 in _COLORES_DISPONIBLES or val or (rgb6 and rgb6 not in ("000000", "FFFFFF", "C0C0C0", "B7B7B7")):
                    horas_dia[d].add(hora)

        # Solo conserva bloques con alguna hora válida (el segundo bloque de Alejandro sustituye al primero)
        if any(horas_dia.values()):
            disp[did] = horas_dia
    return disp


def _extraer_horario_wb(wb: openpyxl.Workbook) -> tuple[dict[str, set[int]], dict[str, list[dict]]]:
    """Lee la hoja `Horario`: (horas_ingles_por_grupo, celdas_por_grupo)."""
    nombre_hoja = next((n for n in wb.sheetnames if n.strip().lower() == "horario"), None)
    if not nombre_hoja:
        return {}, {}
    ws = wb[nombre_hoja]
    ingles_por_grupo: dict[str, set[int]] = {}
    celdas_por_grupo: dict[str, list[dict]] = {}

    grupos_cols = [
        (c, _canon_grupo(ws.cell(2, c).value))
        for c in range(1, ws.max_column + 1)
        if _texto(ws.cell(2, c).value)
    ]

    for gc, grupo in grupos_cols:
        horas_ing: set[int] = set()
        celdas: list[dict] = []
        for r, hora in _FILAS_HORA_HOR.items():
            for d in range(1, 6):
                raw = ws.cell(r, gc + d).value
                if raw is None:
                    continue
                lineas = [_texto(ln) for ln in str(raw).splitlines() if _texto(ln)]
                if not lineas:
                    continue
                primera_norm = _norm(lineas[0])
                if primera_norm in ("RECESO", "NO VIENE EN LA FRANJA"):
                    continue
                # Celda de docente de inglés (una sola línea con el nombre del profesor, no Tutoría)
                if len(lineas) == 1 and "TUTOR" not in primera_norm:
                    horas_ing.add(hora)
                    continue
                if len(lineas) == 1 and "TUTOR" in primera_norm:
                    materia, doc_raw = "TUTORIA", ""
                elif "BADILLO" in primera_norm:
                    materia, doc_raw = "GEOMETRÍA Y TRIGONOMETRÍA", "Badillo"
                else:
                    materia = " ".join(lineas[:-1])
                    doc_raw = lineas[-1]
                celdas.append(
                    {
                        "grupo": grupo,
                        "materia": materia,
                        "docente_raw": doc_raw,
                        "docente_id": _canon_doc_id(doc_raw) if doc_raw else "",
                        "dia": d,
                        "hora": hora,
                        "inicio": f"{hora:02d}:00",
                    }
                )
        ingles_por_grupo[grupo] = horas_ing
        celdas_por_grupo[grupo] = celdas

    # Complementar horarios de inglés desde la hoja "Franjas inglés " si alguna hora no quedó escrita en Horario
    hoja_ing = next((n for n in wb.sheetnames if "ingles" in _norm(n).lower()), None)
    if hoja_ing:
        wfi = wb[hoja_ing]
        for c in range(1, wfi.max_column + 1):
            tit = _texto(wfi.cell(4, c).value or wfi.cell(16, c).value)
            if not tit:
                continue
            row_start = 6 if _texto(wfi.cell(4, c).value) else 18
            gcanon = _canon_grupo(tit.replace("ITI ", "ITIID "))
            for rr in range(row_start, row_start + 10):
                t_val = _texto(wfi.cell(rr, c).value)
                m = re.match(r"(\d{1,2}):(\d{2})", t_val)
                if not m:
                    continue
                hora_ing = int(m.group(1)) + (1 if int(m.group(2)) >= 45 else 0)
                celda_l = _texto(wfi.cell(rr, c + 1).value)
                if celda_l and _norm(celda_l) != "RECESO":
                    ingles_por_grupo.setdefault(gcanon, set()).add(hora_ing)

    return ingles_por_grupo, celdas_por_grupo


def _emparejar_materia(materia_hor: str, candidatas: list[dict]) -> dict | None:
    nh = _norm(materia_hor)
    nh_clean = re.sub(r"[^A-Z0-9 ]", " ", nh).replace("ARTIFICIALD", "ARTIFICIAL")
    tokens_h = {t for t in nh_clean.split() if len(t) > 2}

    mejor = None
    mejor_score = -1
    for a in candidatas:
        na = re.sub(r"[^A-Z0-9 ]", " ", _norm(a["nombre"]))
        if nh_clean == na:
            return a
        if "TUTOR" in nh_clean and "TUTOR" in na:
            return a
        tokens_a = {t for t in na.split() if len(t) > 2}
        comun = len(tokens_h & tokens_a)
        if comun > mejor_score:
            mejor_score = comun
            mejor = a
    return mejor if mejor_score > 0 else None


def _extraer_prioridades_docentes(wb: openpyxl.Workbook) -> dict[str, list[dict]]:
    hoja = next((n for n in wb.sheetnames if _norm(n) == "ASIGNATURASXDOCENTE"), None)
    if not hoja:
        return {}
    ws = wb[hoja]
    salida: dict[str, list[dict]] = {}
    for r in range(2, ws.max_row + 1):
        doc = _texto(ws.cell(r, 2).value)
        asig = _texto(ws.cell(r, 4).value)
        if not doc or not asig:
            continue
        did = _canon_doc_id(doc)
        prio = ws.cell(r, 3).value
        cuat = ws.cell(r, 5).value
        salida.setdefault(did, []).append(
            {
                "asignatura": asig,
                "prioridad": int(float(prio)) if isinstance(prio, (int, float)) else None,
                "cuatrimestre": int(float(cuat)) if isinstance(cuat, (int, float)) else None,
            }
        )
    return salida


def convertir_libro(ruta_excel: str | Path) -> dict:
    """Convierte el libro completo `20263 PlaneaciónITIAula.xlsx` preservando colores y Horario."""
    wb = openpyxl.load_workbook(ruta_excel, data_only=True)
    wm_name = next(n for n in wb.sheetnames if n.strip().lower() == "matriz")
    wm = wb[wm_name]

    disp_celdas = _extraer_disponibilidad_wb(wb)
    ingles_grupo, horario_celdas = _extraer_horario_wb(wb)
    prioridades = _extraer_prioridades_docentes(wb)

    # Ubicar encabezados de docentes en Matriz (fila 5)
    cabecera = next(
        (r for r in range(1, 11) if any(_norm(wm.cell(r, c).value) == "GRUPOS" for c in range(1, wm.max_column + 1))),
        5,
    )
    col_fin = next(
        (c for c in range(1, wm.max_column + 1) if _norm(wm.cell(cabecera, c).value).startswith("¿HORARIO")),
        7,
    )
    cols_docentes = {
        c: _texto(wm.cell(cabecera, c).value)
        for c in range(col_fin + 1, wm.max_column + 1)
        if _texto(wm.cell(cabecera, c).value)
    }

    # Leer materias por grupo desde Matriz
    filas_matriz: list[tuple[str, str, int, int, list[str]]] = []
    grupo_actual = ""
    cap_por_grupo: dict[str, int] = {}
    for r in range(cabecera + 1, wm.max_row + 1):
        nombre = _texto(wm.cell(r, 1).value)
        if not nombre:
            continue
        n_norm = _norm(nombre)
        if n_norm.startswith(("ITIID", "INMERSI", "ITI ")):
            grupo_actual = _canon_grupo(nombre)
            continue
        hrs = wm.cell(r, 4).value if wm.cell(r, 4).value is not None else wm.cell(r, 5).value
        if not grupo_actual or hrs is None:
            continue
        alum_raw = wm.cell(r, 3).value
        if isinstance(alum_raw, (int, float)) and alum_raw > 0:
            cap_por_grupo[grupo_actual] = max(cap_por_grupo.get(grupo_actual, 0), int(float(alum_raw)))
        asignados = [
            d for c, d in cols_docentes.items()
            if wm.cell(r, c).value not in (None, 0, "")
        ]
        filas_matriz.append((grupo_actual, nombre, int(float(hrs)), cap_por_grupo.get(grupo_actual, 35), asignados))

    # Construir asignaturas + salones + docentes conciliando Matriz y Horario
    salones: list[dict] = []
    aulas_por_grupo: dict[str, str] = {}
    asignaturas: list[dict] = []
    asigs_por_grupo: dict[str, list[dict]] = {}
    docentes_nombres: dict[str, str] = {}
    omitidas: list[str] = []

    for grupo, materia, horas, _cap, nombres in filas_matriz:
        if _norm(materia).startswith("INGLES"):
            omitidas.append(f"{grupo}: {materia} ({horas} h) gestionada en Franjas inglés")
            continue

        if grupo not in aulas_por_grupo:
            aula_id = f"A-{_slug(grupo)}"
            aulas_por_grupo[grupo] = aula_id
            cap = max(35, cap_por_grupo.get(grupo, 35))
            salones.append(
                {
                    "id": aula_id,
                    "nombre": f"Aula {grupo}",
                    "capacidad": cap,
                    "franjas": [dict(f) for f in FRANJA_COMPLETA],
                }
            )

        # Franjas del grupo excluyendo su bloque fijo de Inglés y restringiendo Inmersión a tarde
        bloque_ing = ingles_grupo.get(grupo, set())
        if grupo == "Inmersión":
            horas_grupo = {d: {h for h in range(14, 18) if h not in bloque_ing} for d in range(1, 6)}
        else:
            horas_grupo = {d: {h for h in range(HORA_MIN, HORA_MAX) if h not in bloque_ing} for d in range(1, 6)}
        franjas_asig = _horas_a_franjas(horas_grupo)

        doc_ids: list[str] = []
        for nom in nombres:
            did = _canon_doc_id(nom)
            doc_ids.append(did)
            docentes_nombres.setdefault(did, _texto(nom))

        aid = f"{_slug(grupo)}-{len(asignaturas) + 1:02d}"
        asig_obj = {
            "id": aid,
            "nombre": materia,
            "horas_semanales": horas,
            "docentes": doc_ids,
            "grupo": grupo,
            "salones": [aulas_por_grupo[grupo]],
            "franjas": franjas_asig,
        }
        asignaturas.append(asig_obj)
        asigs_por_grupo.setdefault(grupo, []).append(asig_obj)

    # Mapear Horario -> asignaciones_manual y asegurar consistencia Matriz <-> Horario
    asignaciones_manual: list[dict] = []
    sesiones_por_asig: dict[str, list[dict]] = {}
    for grupo, celdas in horario_celdas.items():
        cands = asigs_por_grupo.get(grupo, [])
        if not cands:
            continue
        aula_id = aulas_por_grupo[grupo]
        for cel in celdas:
            asig = _emparejar_materia(cel["materia"], cands)
            if asig is None:
                continue
            did = cel["docente_id"]
            if not did:
                # Ej. Tutoría de Inmersión sin nombre explícito en celda: usar docente ya asignado al grupo libre a esa hora
                did = "JORGE" if grupo == "Inmersión" else (asig["docentes"][0] if asig["docentes"] else "PENDIENTE")
            doc_nom = cel["docente_raw"] or docentes_nombres.get(did, did.title())
            docentes_nombres.setdefault(did, doc_nom)
            sesiones_por_asig.setdefault(asig["id"], []).append(
                {
                    "asignatura": asig["id"],
                    "docente": did,
                    "salon": aula_id,
                    "dia": cel["dia"],
                    "inicio": cel["inicio"],
                }
            )

    # Ajustar horas/docentes cuando la coordinación actualizó Matriz en Horario
    # (ej. 1-2 GERARDO->PENDIENTE, 3-1 PENDIENTE->GERARDO, 7-2 Seguridad HIRAM+JORGE, Inmersión Habilidades 5->4)
    for asig in asignaturas:
        ses = sesiones_por_asig.get(asig["id"], [])
        if not ses:
            continue
        docs_hor = list(dict.fromkeys(s["docente"] for s in ses))
        if not asig["docentes"]:
            asig["docentes"] = docs_hor
        elif len(docs_hor) == 1 and docs_hor[0] != asig["docentes"][0]:
            # La coordinación reasignó la materia en Horario (y en DisponibilidadProfeores para ese grupo)
            asig["docentes"] = docs_hor
        else:
            for d in docs_hor:
                if d not in asig["docentes"]:
                    asig["docentes"].append(d)
        if len(ses) != asig["horas_semanales"]:
            omitidas.append(
                f"{asig['grupo']} · {asig['nombre']}: Matriz={asig['horas_semanales']}h, Horario={len(ses)}h (ajustado a Horario)"
            )
            asig["horas_semanales"] = len(ses)
        asignaciones_manual.extend(ses)

    # Construir lista final de docentes con disponibilidad real + cobertura garantizada de Horario
    docentes: list[dict] = []
    docs_requeridos = sorted(
        {d for a in asignaturas for d in a.get("docentes", [])} | set(docentes_nombres)
    )
    horas_manual_doc: dict[str, dict[int, set[int]]] = {}
    for s in asignaciones_manual:
        horas_manual_doc.setdefault(s["docente"], {}).setdefault(s["dia"], set()).add(int(s["inicio"][:2]))

    for did in docs_requeridos:
        if did in disp_celdas:
            hd = {d: set(disp_celdas[did].get(d, set())) for d in range(1, 6)}
            for d, hs in horas_manual_doc.get(did, {}).items():
                hd.setdefault(d, set()).update(hs)
            franjas_doc = _horas_a_franjas(hd)
        else:
            # Docentes de asignatura sin pestaña propia en DisponibilidadProfeores
            if did in ("BADILLO", "RAMIRO-MARTINEZ-JARAMILLO"):
                franjas_doc = [{"dias": [1, 2, 3, 4, 5], "inicio": "13:00", "fin": "18:00"}]
            else:
                franjas_doc = [dict(f) for f in FRANJA_COMPLETA]
        docentes.append(
            {
                "id": did,
                "nombre": docentes_nombres.get(did, did),
                "franjas": franjas_doc,
            }
        )

    asignaciones_manual.sort(key=lambda c: (c["dia"], c["inicio"], c["asignatura"]))

    return {
        "id": "I5",
        "nombre": "Planeación ITIID 2026-3 (20263 PlaneaciónITIAula.xlsx)",
        "descripcion": (
            f"Datos reales de coordinación: {len(aulas_por_grupo)} grupos, "
            f"{len(asignaturas)} asignaturas ({sum(a['horas_semanales'] for a in asignaturas)} h/sem), "
            f"{len(docentes)} docentes y {len(asignaciones_manual)} sesiones de referencia en hoja Horario."
        ),
        "bloques_reales": BLOQUES_REALES,
        "docentes": docentes,
        "asignaturas": asignaturas,
        "salones": salones,
        "preferencias_docentes": prioridades,
        "advertencias": omitidas,
        "asignaciones_manual": asignaciones_manual,
    }


# ------------------------------------------- Fallback compatible con DataFrames en memoria
def _ventana(texto) -> list[dict]:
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
    tokens = set(clave.split())
    for candidato, franjas in ventanas.items():
        if tokens & set(candidato.split()):
            return franjas
    return [dict(f) for f in FRANJA_COMPLETA]


def _matriz(matriz: pd.DataFrame) -> list[tuple[str, str, int, list[str]]]:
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
            grupo = _canon_grupo(nombre)
            continue
        if cabecera_grupo.startswith(("INMERSI", "ITI ")):
            grupo = ""
            continue
        horas = matriz.iat[r, 3] if pd.notna(matriz.iat[r, 3]) else matriz.iat[r, 4]
        if not grupo or pd.isna(horas):
            continue
        asignados = [d for c, d in docentes.items() if pd.notna(matriz.iat[r, c]) and matriz.iat[r, c]]
        filas.append((grupo, nombre, int(float(horas)), asignados))
    return filas


def convertir(hojas: dict) -> dict:
    """Compatibilidad con dict[str, DataFrame] cuando no se pasa ruta de archivo Excel."""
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
            did = _canon_doc_id(nombre)
            docentes.setdefault(
                did,
                {"id": did, "nombre": nombre, "franjas": _ventana_de(nombre, ventanas)},
            )
        asignaturas.append(
            {
                "id": f"{_slug(grupo)}-{len(asignaturas) + 1:02d}",
                "nombre": materia,
                "horas_semanales": horas,
                "docentes": [_canon_doc_id(n) for n in nombres],
                "grupo": grupo,
                "salones": [aulas_por_grupo[grupo]],
                "franjas": [dict(f) for f in FRANJA_COMPLETA],
            }
        )

    return {
        "id": "I5",
        "nombre": "Planeación ITIID 2026-3",
        "descripcion": (
            f"Generada desde el libro de planeación: {len(aulas_por_grupo)} grupos, "
            f"{len(asignaturas)} materias con docente, {len(docentes)} docentes."
        ),
        "docentes": [docentes[k] for k in sorted(docentes)],
        "asignaturas": asignaturas,
        "salones": salones,
        "advertencias": omitidas,
    }
