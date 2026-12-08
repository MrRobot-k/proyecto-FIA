"""
R1 — Datos y Exportación (Módulo 1, sistema de horarios ITIID).

Contrato del Kit Común:
  * Traduce Excel -> JSON base. NUNCA decide asignaciones.
  * `asignaciones` se exporta vacío: solo R2/R3/R4 lo llenan.
  * El LLM jamás escribe este JSON; solo R5/R6 leen y explican.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

import pandas as pd

SCHEMA_VERSION = "1.0"

# Hojas y columnas obligatorias de la plantilla Excel
HOJAS: dict[str, list[str]] = {
    "docentes": ["id", "nombre", "franjas"],
    "asignaturas": ["id", "nombre", "horas_semanales", "franjas"],
    "salones": ["id", "nombre", "capacidad", "franjas"],
}
CAMPOS_NUMERICOS = {"asignaturas": "horas_semanales", "salones": "capacidad"}

# Código ISO de día: L=1 ... D=7 (acepta acentos y abreviaturas)
DIA_CODIGOS = {
    "L": 1, "LU": 1, "LUN": 1, "LUNES": 1,
    "M": 2, "MA": 2, "MAR": 2, "MARTES": 2,
    "X": 3, "MI": 3, "MIE": 3, "MIERCOLES": 3,
    "J": 4, "JU": 4, "JUE": 4, "JUEVES": 4,
    "V": 5, "VI": 5, "VIE": 5, "VIERNES": 5,
    "S": 6, "SA": 6, "SAB": 6, "SABADO": 6,
    "D": 7, "DO": 7, "DOM": 7, "DOMINGO": 7,
}
DIAS_LABORALES = [1, 2, 3, 4, 5]

# "L-V 07:00-09:00" | "LUN,MIÉ 10:00-12:00" | "07:00-09:00"
_RE_FRANJA = re.compile(
    r"^(?:(?P<dias>[A-Z,\-]+(?:\s+[A-Z,\-]+)*)\s+)?"
    r"(?P<ini>\d{1,2}:\d{2})\s*-\s*(?P<fin>\d{1,2}:\d{2})$"
)


# ------------------------------------------------------------------ franjas
def _norm(texto: str) -> str:
    """Mayúsculas + sin acentos: 'mié' -> 'MIE'."""
    s = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in s if not unicodedata.combining(c)).upper().strip()


def _dia(token: str) -> int:
    if token not in DIA_CODIGOS:
        raise ValueError(f"Día no reconocido: {token!r}")
    return DIA_CODIGOS[token]


def _parse_dias(fragmento: str) -> list[int]:
    frag = re.sub(r"\s+A\s+", "-", _norm(fragmento))  # "LUNES A VIERNES" -> "LUNES-VIERNES"
    dias: set[int] = set()
    for parte in [p for p in re.split(r"[,\s]+", frag) if p]:
        if "-" in parte:
            a, b = parte.split("-", 1)
            da, db = _dia(a), _dia(b)
            if da > db:
                raise ValueError(f"Rango de días invertido: {parte!r}")
            dias.update(range(da, db + 1))
        else:
            dias.add(_dia(parte))
    if not dias:
        raise ValueError(f"Sin días válidos: {fragmento!r}")
    return sorted(dias)


def _hora(texto: str, etiqueta: str) -> str:
    h, _, m = texto.partition(":")
    h, m = int(h), int(m)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(f"Hora {etiqueta} inválida: {texto!r}")
    return f"{h:02d}:{m:02d}"


def parse_franja(texto: str) -> list[dict]:
    """'L-V 07:00-09:00; 14:00-16:00' -> [{'dias':[1..5], 'inicio':'07:00', 'fin':'09:00'}, ...]

    Sin días explícitos se asume L-V. Múltiples rangos separados por ';'.
    """
    resultados: list[dict] = []
    for parte in str(texto).split(";"):
        parte = parte.strip()
        if not parte:
            continue
        m = _RE_FRANJA.match(_norm(parte))
        if not m:
            raise ValueError(f"Franja inválida: {parte!r}")
        dias = _parse_dias(m.group("dias")) if m.group("dias") else DIAS_LABORALES
        ini, fin = _hora(m.group("ini"), "inicio"), _hora(m.group("fin"), "fin")
        if fin <= ini:
            raise ValueError(f"Fin debe ser posterior al inicio: {parte!r}")
        resultados.append({"dias": dias, "inicio": ini, "fin": fin})
    if not resultados:
        raise ValueError("Franja vacía")
    return resultados


# ------------------------------------------------------------------ excel
def cargar_excel(ruta: str | Path) -> dict[str, pd.DataFrame]:
    """Lee todas las hojas y exige la estructura mínima del Kit Común."""
    hojas = pd.read_excel(ruta, sheet_name=None)
    if not isinstance(hojas, dict):
        raise ValueError("El archivo Excel debe contener múltiples hojas.")
    faltantes = [h for h in HOJAS if h not in hojas]
    if faltantes:
        raise ValueError(f"Faltan hojas obligatorias: {faltantes}")
    datos: dict[str, pd.DataFrame] = {}
    for hoja, columnas in HOJAS.items():
        df = hojas[hoja].dropna(how="all")
        faltan = [c for c in columnas if c not in df.columns]
        if faltan:
            raise ValueError(f"Hoja '{hoja}': faltan columnas {faltan}")
        datos[hoja] = df
    return datos


def validar(datos: dict) -> list[str]:
    """Regresa la lista de errores (vacía = datos válidos). No lanza excepciones."""
    errores: list[str] = []
    doc_ids = {
        str(f.get("id")).strip()
        for f in datos.get("docentes", [])
        if not pd.isna(f.get("id")) and str(f.get("id")).strip()
    }
    for hoja, filas in datos.items():
        vistos: set[str] = set()
        for i, fila in enumerate(filas, start=2):  # fila 1 = encabezado
            ident = fila.get("id")
            if pd.isna(ident) or not str(ident).strip():
                errores.append(f"{hoja} fila {i}: id vacío")
            elif str(ident) in vistos:
                errores.append(f"{hoja} fila {i}: id duplicado {ident!r}")
            else:
                vistos.add(str(ident))
            try:
                parse_franja(fila.get("franjas", ""))
            except ValueError as e:
                errores.append(f"{hoja} fila {i}: {e}")
            campo = CAMPOS_NUMERICOS.get(hoja)
            if campo:
                valor = fila.get(campo)
                try:
                    if pd.isna(valor) or float(valor) <= 0:
                        raise ValueError
                except (TypeError, ValueError):
                    errores.append(
                        f"{hoja} fila {i}: {campo} debe ser número > 0 (valor={valor!r})"
                    )
            if hoja == "asignaturas":
                raw_docs = fila.get("docentes")
                if raw_docs is not None and not pd.isna(raw_docs) and str(raw_docs).strip():
                    for did in [d.strip() for d in str(raw_docs).split(",") if d.strip()]:
                        if did not in doc_ids:
                            errores.append(f"{hoja} fila {i}: docente inexistente {did!r}")
    return errores


def revisar_faltantes(paquete: dict) -> list[str]:
    """Revisión de faltantes e inconsistencias cruzadas en un paquete JSON."""
    from kit_comun import candidatos

    advertencias: list[str] = []
    for clave in ("docentes", "asignaturas", "salones"):
        if not paquete.get(clave):
            advertencias.append(f"No hay registros en '{clave}'.")
    if advertencias:
        return advertencias

    dom = candidatos(paquete)
    doc_ids = {d["id"] for d in paquete.get("docentes", [])}
    for asig in paquete.get("asignaturas", []):
        aid = asig["id"]
        for did in asig.get("docentes") or []:
            if did not in doc_ids:
                advertencias.append(f"Asignatura {aid}: docente {did!r} no existe en docentes.")
        cands = dom.get(aid, [])
        horas = int(asig.get("horas_semanales", 0))
        bloques_distintos = {(c["dia"], c["inicio"]) for c in cands}
        if not cands:
            advertencias.append(f"Asignatura {aid}: sin candidatos viables (cruce de disponibilidad).")
        elif len(bloques_distintos) < horas:
            advertencias.append(
                f"Asignatura {aid}: requiere {horas}h pero solo tiene {len(bloques_distintos)} bloques viables."
            )
    return advertencias


# ------------------------------------------------------------- exportación
def _parse_docentes_celda(valor) -> list[str]:
    if valor is None or pd.isna(valor):
        return []
    if isinstance(valor, list):
        return [str(v).strip() for v in valor if str(v).strip()]
    return [p.strip() for p in str(valor).split(",") if p.strip()]


def estructurar(datos: dict) -> dict:
    """DataFrame/dict crudo -> JSON base con franjas ya parseadas."""
    salida: dict[str, list[dict]] = {}
    for hoja, filas in datos.items():
        lista = []
        for fila in filas:
            item: dict = {
                "id": str(fila["id"]).strip(),
                "nombre": str(fila.get("nombre") or "").strip(),
                "franjas": parse_franja(fila.get("franjas", "")),
            }
            campo = CAMPOS_NUMERICOS.get(hoja)
            if campo:
                item[campo] = int(float(fila[campo]))
            if hoja == "asignaturas":
                docs = _parse_docentes_celda(fila.get("docentes"))
                if docs:
                    item["docentes"] = docs
                grupo = fila.get("grupo")
                if grupo is not None and not pd.isna(grupo) and str(grupo).strip():
                    item["grupo"] = str(grupo).strip()
            lista.append(item)
        salida[hoja] = lista
    return salida


def exportar_json(datos: dict, ruta: str | Path) -> Path:
    paquete = {
        "version": SCHEMA_VERSION,
        "generado_en": datetime.now().isoformat(timespec="seconds"),
        **datos,
        # Reservado: lo escriben solo R2/R3/R4. El LLM nunca lo toca.
        "asignaciones": [],
    }
    destino = Path(ruta)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(
        json.dumps(paquete, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return destino


def _exportar_paquete(paquete: dict, ruta_json: str | Path) -> Path:
    destino = Path(ruta_json)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(
        json.dumps(paquete, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return destino


def procesar(ruta_excel: str | Path, ruta_json: str | Path | None = None) -> dict:
    """Carga -> valida -> estructura -> (exporta). Lanza ValueError si hay errores.

    Si el libro es el de planeación ITI (Matriz + DisponibilidadProfeores) se
    traduce con `r1_planeacion`; si no, se usa la plantilla del Kit Común.
    """
    from r1_planeacion import convertir_libro, es_planeacion

    # header=None: el libro de planeación no usa una fila de encabezado fija.
    libro = pd.read_excel(ruta_excel, sheet_name=None, header=None)
    if isinstance(libro, dict) and es_planeacion(libro):
        paquete = {
            "version": SCHEMA_VERSION,
            "generado_en": datetime.now().isoformat(timespec="seconds"),
            **convertir_libro(ruta_excel),
            "asignaciones": [],
        }
        if ruta_json:
            _exportar_paquete(paquete, ruta_json)
        return paquete

    hojas = cargar_excel(ruta_excel)
    crudo = {h: df.to_dict("records") for h, df in hojas.items()}
    errores = validar(crudo)
    if errores:
        raise ValueError("Datos inválidos:\n- " + "\n- ".join(errores))
    salida = estructurar(crudo)
    if ruta_json:
        exportar_json(salida, ruta_json)
    return salida


# ------------------------------------------- exportación de horarios (Excel / PDF)
_NOMBRE_DIA = {
    1: "Lunes",
    2: "Martes",
    3: "Miércoles",
    4: "Jueves",
    5: "Viernes",
    6: "Sábado",
    7: "Domingo",
}


def _construir_matriz(
    asignaciones: list[dict],
    dias: list[int],
    horas: list[str],
    fmt,
    bloques_reales: dict[str, str] | None = None,
) -> list[list[str]]:
    """Construye tabla [encabezado, fila_hora_1, ...] para una vista."""
    celdas: dict[tuple[int, str], list[str]] = {}
    for a in asignaciones:
        celdas.setdefault((a["dia"], a["inicio"]), []).append(fmt(a))
    encabezado = ["Hora"] + [_NOMBRE_DIA.get(d, f"Día {d}") for d in dias]
    filas = [encabezado]
    for h in horas:
        etiqueta = f"{h}\n({bloques_reales[h]})" if bloques_reales and h in bloques_reales else h
        fila = [etiqueta] + ["\n".join(celdas.get((d, h), [])) or "—" for d in dias]
        filas.append(fila)
    return filas


def _preparar_vistas(paquete: dict) -> dict:
    """Prepara las 4 vistas oficiales (Sábana General, Docente, Grupo, Aula) y el reporte."""
    from validador import validar as validar_horario

    reporte = validar_horario(paquete)
    bloques_reales = paquete.get("bloques_reales") or None
    docs = {d["id"]: d for d in paquete.get("docentes", [])}
    asigs = {a["id"]: a for a in paquete.get("asignaturas", [])}
    salones = {s["id"]: s for s in paquete.get("salones", [])}
    asigs_list = sorted(
        paquete.get("asignaciones", []),
        key=lambda c: (c.get("dia", 0), c.get("inicio", ""), c.get("asignatura", "")),
    )

    dias_usados = sorted({c["dia"] for c in asigs_list if isinstance(c.get("dia"), int)})
    dias = sorted(set(DIAS_LABORALES) | set(dias_usados))
    horas_int = [int(c["inicio"][:2]) for c in asigs_list if isinstance(c.get("inicio"), str) and ":" in c["inicio"]]
    if horas_int:
        horas = [f"{h:02d}:00" for h in range(min(horas_int), max(horas_int) + 1)]
    else:
        horas = [f"{h:02d}:00" for h in range(7, 15)]

    def _grupo_de(aid: str) -> str:
        return str(asigs.get(aid, {}).get("grupo") or aid)

    def _fmt_sabana(c: dict) -> str:
        aid, did, sid = c["asignatura"], c["docente"], c["salon"]
        return f"[{_grupo_de(aid)}] {aid} · {did} · {sid}"

    def _fmt_doc(c: dict) -> str:
        aid, sid = c["asignatura"], c["salon"]
        anom = asigs.get(aid, {}).get("nombre") or aid
        return f"{anom} ({aid})\nGrupo: {_grupo_de(aid)} | Aula: {sid}"

    def _fmt_grupo(c: dict) -> str:
        aid, did, sid = c["asignatura"], c["docente"], c["salon"]
        anom = asigs.get(aid, {}).get("nombre") or aid
        dnom = docs.get(did, {}).get("nombre") or did
        return f"{anom} ({aid})\nDoc: {dnom} | Aula: {sid}"

    def _fmt_aula(c: dict) -> str:
        aid, did = c["asignatura"], c["docente"]
        anom = asigs.get(aid, {}).get("nombre") or aid
        dnom = docs.get(did, {}).get("nombre") or did
        return f"{anom} ({_grupo_de(aid)})\nDoc: {dnom}"

    sabana = _construir_matriz(asigs_list, dias, horas, _fmt_sabana, bloques_reales)

    por_docente = []
    for did in sorted(docs):
        sub = [c for c in asigs_list if c.get("docente") == did]
        titulo = f"{did} — {docs[did].get('nombre', '')}".strip(" —")
        por_docente.append((titulo, _construir_matriz(sub, dias, horas, _fmt_doc, bloques_reales)))

    grupos_unicos: dict[str, list[str]] = {}
    for aid in sorted(asigs):
        grupos_unicos.setdefault(_grupo_de(aid), []).append(aid)
    por_grupo = []
    for gid in sorted(grupos_unicos):
        aids = set(grupos_unicos[gid])
        sub = [c for c in asigs_list if c.get("asignatura") in aids]
        titulo = f"Grupo {gid} ({', '.join(sorted(aids))})" if gid != next(iter(aids)) or len(aids) > 1 else f"{gid} — {asigs[gid].get('nombre', '')}".strip(" —")
        por_grupo.append((titulo, _construir_matriz(sub, dias, horas, _fmt_grupo, bloques_reales)))

    por_aula = []
    for sid in sorted(salones):
        sub = [c for c in asigs_list if c.get("salon") == sid]
        titulo = f"{sid} — {salones[sid].get('nombre', '')} (cap. {salones[sid].get('capacidad', '?')})"
        por_aula.append((titulo, _construir_matriz(sub, dias, horas, _fmt_aula, bloques_reales)))

    detalle = [
        [
            _NOMBRE_DIA.get(c["dia"], str(c["dia"])),
            c["inicio"],
            _grupo_de(c["asignatura"]),
            c["asignatura"],
            asigs.get(c["asignatura"], {}).get("nombre", ""),
            c["docente"],
            docs.get(c["docente"], {}).get("nombre", ""),
            c["salon"],
            salones.get(c["salon"], {}).get("nombre", ""),
        ]
        for c in asigs_list
    ]
    return {
        "reporte": reporte,
        "sabana": sabana,
        "por_docente": por_docente,
        "por_grupo": por_grupo,
        "por_aula": por_aula,
        "detalle": detalle,
    }


def _escribir_tabla_xlsx(ws, fila_ini: int, titulo: str, tabla: list[list[str]]) -> int:
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    borde = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )
    fill_hdr = PatternFill("solid", fgColor="1E3A5F")
    fill_par = PatternFill("solid", fgColor="F8FAFC")
    font_hdr = Font(bold=True, color="FFFFFF", size=10)
    font_tit = Font(bold=True, color="1E3A5F", size=11)

    ws.cell(row=fila_ini, column=1, value=titulo).font = font_tit
    r = fila_ini + 1
    for idx_f, fila in enumerate(tabla):
        for idx_c, val in enumerate(fila, start=1):
            celda = ws.cell(row=r, column=idx_c, value=val)
            celda.border = borde
            celda.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center" if idx_c == 1 or idx_f == 0 else "left")
            if idx_f == 0:
                celda.fill = fill_hdr
                celda.font = font_hdr
            elif idx_f % 2 == 0:
                celda.fill = fill_par
        if idx_f > 0:
            max_lineas = max(str(v).count("\n") + 1 for v in fila)
            ws.row_dimensions[r].height = max(20, 15 * max_lineas)
        r += 1
    return r + 1


def _autoajustar_xlsx(ws) -> None:
    from openpyxl.utils import get_column_letter

    for col in ws.columns:
        letra = get_column_letter(col[0].column)
        ancho = max(
            (max((len(line) for line in str(c.value or "").splitlines()), default=0) for c in col),
            default=10,
        )
        ws.column_dimensions[letra].width = min(max(ancho + 4, 12), 42)


def exportar_excel_horarios(paquete: dict, ruta_xlsx: str | Path) -> Path:
    """Exporta sábana general ITIID, horarios por docente, por grupo y por aula a Excel."""
    from openpyxl import Workbook

    vistas = _preparar_vistas(paquete)
    rep = vistas["reporte"]
    wb = Workbook()

    ws_gen = wb.active
    ws_gen.title = "Sabana_General_ITIID"
    estado = "VÁLIDO" if rep["valido"] else f"INVÁLIDO ({len(rep['violaciones_duras'])} violaciones)"
    resumen = f"Sábana General ITIID | Estado: {estado} | Penalización blanda: {rep['penalizacion_blanda']} | Asignaciones: {len(vistas['detalle'])}"
    fila = _escribir_tabla_xlsx(ws_gen, 1, resumen, vistas["sabana"])
    enc_det = ["Día", "Inicio", "Grupo", "ID Asig.", "Asignatura", "ID Doc.", "Docente", "ID Aula", "Aula"]
    _escribir_tabla_xlsx(ws_gen, fila + 1, "Detalle de asignaciones", [enc_det] + vistas["detalle"])
    _autoajustar_xlsx(ws_gen)

    for nombre_hoja, bloques in (
        ("Por_Docente", vistas["por_docente"]),
        ("Por_Grupo", vistas["por_grupo"]),
        ("Por_Aula", vistas["por_aula"]),
    ):
        ws = wb.create_sheet(title=nombre_hoja)
        f = 1
        for tit, tabla in bloques:
            f = _escribir_tabla_xlsx(ws, f, tit, tabla)
        _autoajustar_xlsx(ws)

    destino = Path(ruta_xlsx)
    destino.parent.mkdir(parents=True, exist_ok=True)
    wb.save(destino)
    return destino


def exportar_pdf_horarios(paquete: dict, ruta_pdf: str | Path) -> Path:
    """Exporta sábana general ITIID, horarios por docente, por grupo y por aula a PDF."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    vistas = _preparar_vistas(paquete)
    rep = vistas["reporte"]
    destino = Path(ruta_pdf)
    destino.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(destino),
        pagesize=landscape(letter),
        leftMargin=24,
        rightMargin=24,
        topMargin=24,
        bottomMargin=24,
    )
    estilos = getSampleStyleSheet()
    st_titulo = ParagraphStyle("TitITIID", parent=estilos["Heading1"], fontSize=14, textColor=colors.HexColor("#1E3A5F"))
    st_sub = ParagraphStyle("SubITIID", parent=estilos["Heading2"], fontSize=11, textColor=colors.HexColor("#1E3A5F"), spaceBefore=8, spaceAfter=4)
    st_celda = ParagraphStyle("Celda", parent=estilos["Normal"], fontSize=7.5, leading=9.5)
    st_hdr = ParagraphStyle("Hdr", parent=estilos["Normal"], fontSize=8, leading=10, textColor=colors.white)

    def _tabla_rl(matriz: list[list[str]]) -> Table:
        n_cols = len(matriz[0])
        ancho_hora = 48
        ancho_dia = (landscape(letter)[0] - 48 - ancho_hora) / max(n_cols - 1, 1)
        anchos = [ancho_hora] + [ancho_dia] * (n_cols - 1)
        data = [
            [Paragraph(str(c).replace("\n", "<br/>"), st_hdr if r == 0 else st_celda) for c in fila]
            for r, fila in enumerate(matriz)
        ]
        t = Table(data, colWidths=anchos, repeatRows=1)
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        return t

    elementos = []
    estado = "VÁLIDO" if rep["valido"] else f"INVÁLIDO ({len(rep['violaciones_duras'])} violaciones)"
    elementos.append(Paragraph("Sistema Inteligente de Horarios — ITIID", st_titulo))
    elementos.append(
        Paragraph(
            f"Estado del validador: <b>{estado}</b> &nbsp;|&nbsp; "
            f"Penalización blanda: <b>{rep['penalizacion_blanda']}</b> &nbsp;|&nbsp; "
            f"Sesiones: <b>{len(vistas['detalle'])}</b>",
            estilos["Normal"],
        )
    )
    elementos.append(Spacer(1, 8))
    elementos.append(Paragraph("Sábana General de Horario ITIID", st_sub))
    elementos.append(_tabla_rl(vistas["sabana"]))

    for seccion, bloques in (
        ("Horarios por Docente", vistas["por_docente"]),
        ("Horarios por Grupo", vistas["por_grupo"]),
        ("Horarios por Aula", vistas["por_aula"]),
    ):
        elementos.append(PageBreak())
        elementos.append(Paragraph(seccion, st_titulo))
        for tit, mat in bloques:
            elementos.append(Paragraph(tit, st_sub))
            elementos.append(_tabla_rl(mat))
            elementos.append(Spacer(1, 8))

    doc.build(elementos)
    return destino


def exportar_plantilla_excel(ruta_xlsx: str | Path) -> Path:
    """Genera una plantilla Excel compatible con el Kit Común."""
    destino = Path(ruta_xlsx)
    destino.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(destino, engine="openpyxl") as w:
        pd.DataFrame(
            [
                {"id": "D1", "nombre": "Docente 1 (Anon.)", "franjas": "L-V 07:00-14:00"},
                {"id": "D2", "nombre": "Docente 2 (Anon.)", "franjas": "L-V 09:00-16:00"},
            ]
        ).to_excel(w, sheet_name="docentes", index=False)
        pd.DataFrame(
            [
                {
                    "id": "A1",
                    "nombre": "Fundamentos de IA",
                    "horas_semanales": 4,
                    "franjas": "L-V 07:00-15:00",
                    "docentes": "D1",
                    "grupo": "ITIID-7A",
                },
                {
                    "id": "A2",
                    "nombre": "Ingeniería de Software",
                    "horas_semanales": 4,
                    "franjas": "L-V 07:00-15:00",
                    "docentes": "D2",
                    "grupo": "ITIID-7A",
                },
            ]
        ).to_excel(w, sheet_name="asignaturas", index=False)
        pd.DataFrame(
            [
                {"id": "S1", "nombre": "Aula A-101", "capacidad": 35, "franjas": "L-V 07:00-18:00"},
                {"id": "S2", "nombre": "Lab. Cómputo 1", "capacidad": 30, "franjas": "L-V 07:00-18:00"},
            ]
        ).to_excel(w, sheet_name="salones", index=False)
    return destino


if __name__ == "__main__":
    import argparse

    if len(sys.argv) == 3 and not sys.argv[1].startswith("-"):
        procesar(sys.argv[1], sys.argv[2])
        raise SystemExit(0)

    ap = argparse.ArgumentParser(description="R1: carga Excel->JSON y exportación de horarios a Excel/PDF")
    ap.add_argument("--excel", help="Excel de entrada para convertir a JSON")
    ap.add_argument("--json", help="Ruta JSON de entrada (para exportar) o salida (con --excel)")
    ap.add_argument("--exportar-xlsx", help="Exporta sábana general, docente, grupo y aula a Excel")
    ap.add_argument("--exportar-pdf", help="Exporta sábana general, docente, grupo y aula a PDF")
    ap.add_argument("--plantilla", help="Genera plantilla Excel vacía/ejemplo")
    args = ap.parse_args()

    if args.plantilla:
        print(f"Plantilla generada: {exportar_plantilla_excel(args.plantilla)}")
    if args.excel:
        procesar(args.excel, args.json)
        print(f"Excel procesado -> {args.json or '(en memoria)'}")
    if args.exportar_xlsx or args.exportar_pdf:
        if not args.json:
            ap.error("Indica --json con el horario generado para exportar")
        from kit_comun import cargar_paquete

        paq = cargar_paquete(args.json)
        if args.exportar_xlsx:
            print(f"Excel exportado -> {exportar_excel_horarios(paq, args.exportar_xlsx)}")
        if args.exportar_pdf:
            print(f"PDF exportado -> {exportar_pdf_horarios(paq, args.exportar_pdf)}")
