# Sistema Inteligente de Generación de Horarios · ITIID

Genera horarios académicos válidos y de baja penalización a partir de docentes,
asignaturas y salones, comparando tres métodos de optimización (CP-SAT, algoritmo
genético y búsqueda local) y usando LLM solo para extraer preferencias, explicar
conflictos y proponer ediciones puntuales al horario —siempre arbitradas por el
validador.

## Requisitos

- Python **3.11 o superior**
- Dependencias: `pandas`, `openpyxl`, `ortools`, `starlette`, `uvicorn`, `reportlab`

```bash
pip install pandas openpyxl ortools starlette uvicorn reportlab
```

## Arranque rápido

```bash
# 1. Aplicación web (http://127.0.0.1:8000)
PYTHONPATH=src python3 src/web_app.py

# 2. Pruebas automatizadas
python3 -m pytest -v

# 3. Comparar los tres métodos sobre una instancia
PYTHONPATH=src python3 src/evaluar.py data/instancias/I5_planeacion_20263.json --limite 8
```

## Documentación

| Documento | Contenido |
| --- | --- |
| [`docs/documentacion.md`](docs/documentacion.md) | Documentación completa: tutorial, guías de uso, referencia y explicación. |
| [`docs/como_funciona.md`](docs/como_funciona.md) | Detalles internos: contrato Kit Común, módulo por módulo, invariantes. |
| [`docs/informe_proyecto.md`](docs/informe_proyecto.md) | Informe académico: formulación matemática y resultados experimentales. |

## Estructura

```
src/     código (kit_comun, validador, R1–R6, web_app, evaluar)
data/    instancias I1–I5, plantilla Excel, dataset de preferencias, config LLM
tests/   pruebas automatizadas (pytest)
docs/    documentación
```

## Regla central

El motor de optimización y `src/validador.py` **deciden** qué horario es válido.
El LLM solo traduce preferencias en español a restricciones (R5), explica
conflictos y propone ediciones puntuales (R6, modo experimental **R6-d**) que
**solo se aplican si el validador las aprueba con 0 violaciones duras**, siempre
con revisión humana previa.
