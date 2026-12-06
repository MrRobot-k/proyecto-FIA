"""Pruebas unitarias de R1 (Datos y Exportación)."""

import json
import sys
from pathlib import Path
from typing import cast

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import r1_data  # noqa: E402


# ------------------------------------------------------------- parse_franja
def test_franja_simple_sin_dias_asume_laborales():
    assert r1_data.parse_franja("07:00-09:00") == [
        {"dias": [1, 2, 3, 4, 5], "inicio": "07:00", "fin": "09:00"}
    ]


def test_franja_rango_de_dias():
    assert r1_data.parse_franja("L-V 07:00-09:00")[0]["dias"] == [1, 2, 3, 4, 5]


def test_franja_dias_enumerados_con_acentos():
    res = r1_data.parse_franja("lun,mié,vie 10:00-12:00")
    assert res[0]["dias"] == [1, 3, 5]
    assert res[0]["inicio"] == "10:00" and res[0]["fin"] == "12:00"


def test_franja_dias_en_palabras():
    assert r1_data.parse_franja("Lunes a Viernes 08:00-10:00")[0]["dias"] == [1, 2, 3, 4, 5]


def test_franja_multiples_separadas_por_punto_y_coma():
    res = r1_data.parse_franja("L-V 07:00-09:00; 14:00-16:00")
    assert len(res) == 2
    assert res[1] == {"dias": [1, 2, 3, 4, 5], "inicio": "14:00", "fin": "16:00"}


def test_franja_hora_se_unifica_a_dos_digitos():
    assert r1_data.parse_franja("7:00-9:05")[0] == {
        "dias": [1, 2, 3, 4, 5],
        "inicio": "07:00",
        "fin": "09:05",
    }


@pytest.mark.parametrize(
    "texto",
    ["", "  ", "07:00", "25:00-26:00", "10:00-10:00", "09:00-08:00",
     "XY 07:00-09:00", "L-V 07:00", "nada"],
)
def test_franjas_invalidas_lanzan_value_error(texto):
    with pytest.raises(ValueError):
        r1_data.parse_franja(texto)


# ------------------------------------------------------------------ excel
@pytest.fixture
def excel(tmp_path: Path) -> Path:
    with pd.ExcelWriter(tmp_path / "datos.xlsx", engine="openpyxl") as w:
        pd.DataFrame(
            [{"id": "D1", "nombre": "Ana", "franjas": "L-V 07:00-12:00"}]
        ).to_excel(w, sheet_name="docentes", index=False)
        pd.DataFrame(
            [{"id": "A1", "nombre": "IA", "horas_semanales": 4, "franjas": "L-V 07:00-12:00"}]
        ).to_excel(w, sheet_name="asignaturas", index=False)
        pd.DataFrame(
            [{"id": "S1", "nombre": "Lab 1", "capacidad": 30, "franjas": "L-V 07:00-18:00"}]
        ).to_excel(w, sheet_name="salones", index=False)
    return tmp_path / "datos.xlsx"


def test_cargar_excel_falta_hoja(tmp_path: Path):
    ruta = tmp_path / "mal.xlsx"
    pd.DataFrame([{"id": "D1", "nombre": "Ana", "franjas": "L-V 07:00-12:00"}]).to_excel(
        ruta, sheet_name="docentes", index=False
    )
    with pytest.raises(ValueError, match="hojas"):
        r1_data.cargar_excel(ruta)


def test_validar_detecta_errores():
    datos = {
        "docentes": [
            {"id": "D1", "nombre": "Ana", "franjas": "L-V 07:00-12:00"},
            {"id": "D1", "nombre": "Bo", "franjas": "hora mala"},
        ],
        "asignaturas": [{"id": "A1", "nombre": "IA", "horas_semanales": -3, "franjas": "07:00-09:00"}],
        "salones": [{"id": "S1", "nombre": "Lab", "capacidad": 30, "franjas": "07:00-18:00"}],
    }
    errores = r1_data.validar(datos)
    assert any("duplicado" in e for e in errores)
    assert any("Franja inválida" in e for e in errores)
    assert any("horas_semanales" in e for e in errores)


def test_validar_datos_buenos_no_errores(excel: Path):
    crudo = {h: df.to_dict("records") for h, df in r1_data.cargar_excel(excel).items()}
    assert r1_data.validar(crudo) == []


# ------------------------------------------------------------- exportación
def test_procesar_y_exportar(excel: Path, tmp_path: Path):
    salida = tmp_path / "base.json"
    datos = r1_data.procesar(excel, salida)
    paquete = json.loads(salida.read_text(encoding="utf-8"))

    assert paquete["version"] == r1_data.SCHEMA_VERSION
    assert paquete["asignaciones"] == []  # reservado a R2/R3/R4
    assert paquete["docentes"][0]["franjas"][0]["dias"] == [1, 2, 3, 4, 5]
    assert paquete["salones"][0]["capacidad"] == 30
    assert datos["asignaturas"][0]["horas_semanales"] == 4


def test_procesar_con_errores_lanza(excel: Path):
    hojas = {h: cast(pd.DataFrame, pd.read_excel(excel, sheet_name=h)) for h in r1_data.HOJAS}
    hojas["docentes"].loc[0, "franjas"] = "basura"
    with pd.ExcelWriter(excel, engine="openpyxl") as w:
        for nombre, df in hojas.items():
            df.to_excel(w, sheet_name=nombre, index=False)
    with pytest.raises(ValueError, match="Datos inválidos"):
        r1_data.procesar(excel)


# --------------------------------------------------- libro real de planeación
PLANEACION = Path(__file__).resolve().parents[1] / "20263 PlaneaciónITIAula.xlsx"


@pytest.mark.skipif(not PLANEACION.exists(), reason="libro de planeación no presente")
def test_procesar_libro_planeacion():
    paquete = r1_data.procesar(PLANEACION)
    assert paquete["id"] == "I5"
    assert paquete["asignaciones"] == []
    assert paquete["docentes"] and paquete["asignaturas"] and paquete["salones"]
    # Cada materia queda restringida a un aula y a docentes existentes.
    docs = {d["id"] for d in paquete["docentes"]}
    for asig in paquete["asignaturas"]:
        assert asig["docentes"] and set(asig["docentes"]) <= docs
        assert len(asig["salones"]) == 1
    assert r1_data.revisar_faltantes(paquete) == []
