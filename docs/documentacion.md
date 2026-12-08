# Documentación del Sistema de Generación de Horarios ITIID

Guía completa para el **coordinador académico y usuario final**, con una sección
final de referencia técnica para quien mantenga el sistema.

**Otros documentos del proyecto:**

- [`como_funciona.md`](como_funciona.md) — detalles internos, módulo por módulo.
- [`informe_proyecto.md`](informe_proyecto.md) — informe académico y resultados experimentales.

---

## Tabla de contenido

1. [Qué es el sistema](#1-qué-es-el-sistema)
2. [Tutorial: su primer horario en 10 minutos](#2-tutorial-su-primer-horario-en-10-minutos)
3. [Guías de uso](#3-guías-de-uso)
   - 3.1 [Cargar datos desde Excel](#31-cargar-datos-desde-excel)
   - 3.2 [Generar y validar un horario](#32-generar-y-validar-un-horario)
   - 3.3 [Comparar métodos (tabla de posiciones)](#33-comparar-métodos-tabla-de-posiciones)
   - 3.4 [Extraer preferencias escritas en español (R5)](#34-extraer-preferencias-escritas-en-español-r5)
   - 3.5 [Explicar conflictos y pedir cambios (R6)](#35-explicar-conflictos-y-pedir-cambios-r6)
   - 3.6 [Exportar reportes Excel y PDF](#36-exportar-reportes-excel-y-pdf)
4. [Referencia](#4-referencia)
   - 4.1 [Estructura del proyecto](#41-estructura-del-proyecto)
   - 4.2 [Módulos R1–R6](#42-módulos-r1r6)
   - 4.3 [Las 4 pestañas de la aplicación web](#43-las-4-pestañas-de-la-aplicación-web)
   - 4.4 [API web (endpoints)](#44-api-web-endpoints)
   - 4.5 [Formato de la instancia JSON (Kit Común)](#45-formato-de-la-instancia-json-kit-común)
   - 4.6 [Formato de la plantilla Excel](#46-formato-de-la-plantilla-excel)
   - 4.7 [Instancias incluidas (I1–I5)](#47-instancias-incluidas-i1i5)
   - 4.8 [Línea de comandos (CLI)](#48-línea-de-comandos-cli)
   - 4.9 [Pruebas automatizadas](#49-pruebas-automatizadas)
5. [Explicación](#5-explicación)
   - 5.1 [Kit Común y el validador como árbitro](#51-kit-común-y-el-validador-como-árbitro)
   - 5.2 [Restricciones duras vs. penalización blanda](#52-restricciones-duras-vs-penalización-blanda)
   - 5.3 [Escenarios A, B y C](#53-escenarios-a-b-y-c)
   - 5.4 [Por qué el LLM nunca asigna clases](#54-por-qué-el-llm-nunca-asigna-clases)
   - 5.5 [Ética, privacidad y supervisión humana](#55-ética-privacidad-y-supervisión-humana)
6. [Preguntas frecuentes y solución de problemas](#6-preguntas-frecuentes-y-solución-de-problemas)

---

## 1. Qué es el sistema

El sistema genera **horarios académicos del programa ITIID** (ingeniería en
tecnologías de la información) a partir de tres listas: docentes con su
disponibilidad, asignaturas con sus horas semanales y salones con su capacidad y
disponibilidad.

Lo que hace:

- **Importa datos** desde un archivo Excel con una plantilla estructurada.
- **Genera horarios** con tres métodos de optimización distintos, garantizando que
  salgan **válidos** (sin cruces de docente, salón ni grupo, respetando
  disponibilidades y horas semanales).
- **Compara métodos** en una tabla de posiciones con el mismo criterio de
  evaluación y el mismo límite de tiempo.
- **Asistente LLM**: convierte preferencias escritas en español en restricciones
  del modelo, y explica en lenguaje claro los conflictos detectados.
- **Exporta** el resultado en Excel y PDF en cuatro vistas: sábana general, por
  docente, por grupo y por aula.

Lo que **no** hace: el sistema nunca asigna clases "a su criterio" sin pasar por
el validador, y ninguna restricción extraída por el LLM se aplica sin que una
persona la revise.

---

## 2. Tutorial: su primer horario en 10 minutos

**Objetivo:** obtener un horario válido de la instancia de ejemplo y descargarlo
en Excel.

**Requisitos:** Python 3.11+ y las dependencias instaladas:

```bash
pip install pandas openpyxl ortools starlette uvicorn reportlab
```

**Paso 1 — Arranque la aplicación web.**

```bash
PYTHONPATH=src python3 src/web_app.py
```

Abra <http://127.0.0.1:8000> en el navegador.

**Paso 2 — Cargue una instancia (pestaña "1. Datos e Instancias").**

En *Instancias del Kit Común* verá la lista I1–I5. Seleccione
`I5_planeacion_20263.json` (la más completa, con datos de planeación reales
anonimizados) y pulse **Cargar instancia**. Las tablas de asignaturas, docentes,
salones y restricciones se rellenan automáticamente.

**Paso 3 — Genere el horario (pestaña "2. Generador y Sábanas").**

- Método: **CP-SAT (R2)** (el más rápido y de mejor calidad).
- Escenario: **C** (equilibrado; ver [5.3](#53-escenarios-a-b-y-c)).
- Límite de tiempo: `10` segundos.

Pulse **Generar y Validar**. Aparecerá el resultado: si es **válido**, verá
violaciones duras = 0 y la penalización blanda obtenida.

**Paso 4 — Revise las vistas.**

En *Vistas de Horario* cambie entre **Sábana General ITIID**, **Por Docente**,
**Por Grupo** y **Por Aula** para revisar el resultado desde la perspectiva que
le interese.

**Paso 5 — Descargue el reporte.**

Pulse **Exportar Excel (.xlsx)** o **Exportar PDF (.pdf)**. Ambos botones se
activan solo después de generar un horario válido.

**Paso 6 — (Opcional) Compare métodos.**

En la pestaña "3. Comparativa y Posiciones", pulse **Ejecutar Comparativa** para
ver a CP-SAT, algoritmo genético y búsqueda local compitiendo bajo el mismo
validador y el mismo límite de tiempo.

---

## 3. Guías de uso

### 3.1 Cargar datos desde Excel

**Cuándo usarlo:** cuando tenga los datos de un periodo nuevo en un archivo
Excel y quiera convertirlos en una instancia del sistema.

1. En la pestaña **1. Datos e Instancias**, pulse **Descargar Plantilla**
   (`plantilla_itiid.xlsx`).
2. Llene las tres hojas obligatorias:

   | Hoja | Columnas obligatorias |
   | --- | --- |
   | `docentes` | `id`, `nombre`, `franjas` |
   | `asignaturas` | `id`, `nombre`, `horas_semanales`, `franjas` |
   | `salones` | `id`, `nombre`, `capacidad`, `franjas` |

3. Las **franjas** describen disponibilidad en texto plano, por ejemplo:
   - `L-V 07:00-09:00` — de lunes a viernes, de 7 a 9.
   - `LUN,MIÉ 10:00-12:00` — lunes y miércoles.
   - `07:00-09:00` — todos los días laborables.
   - Días aceptados: `L M X J V S D` (también nombres completos con o sin
     acento). Horas en punto: `07:00`, `08:00`… (medio horario no válido).
4. Pulse **Importar Excel**. El sistema valida el archivo y muestra las entidades
   cargadas. Si algo falta, verá el detalle del faltante en pantalla.

> Conviene dejar `asignaciones` vacía: las asignaturas las decide el motor de
> optimización (R2/R3/R4), no el archivo de entrada.

### 3.2 Generar y validar un horario

**Cuándo usarlo:** ya tiene cargadas las asignaturas, docentes y salones.

1. Pestaña **2. Generador y Sábanas**.
2. Elija **método**:
   - **CP-SAT (R2)** — recomendado por defecto: óptimos en menos de un segundo.
   - **Algoritmo genético (R3)** — más lento, útil para comparar.
   - **Búsqueda local + MRV (R4)** — rápido, buena alternativa.
3. Elija **escenario** (`A`, `B` o `C`) y **límite de tiempo** en segundos.
4. Pulse **Generar y Validar**.
5. Revise el resultado: el sistema muestra si es **válido**, las violaciones
   duras (deben ser 0) y la penalización blanda (menor es mejor).

Si la instancia ya tiene un horario previo (p. ej. `I4_cambio.json`), el método
puede operar en modo **reprogramación**, conservando las asignaciones existentes
y cambiando solo lo necesario (mínimo cambio).

### 3.3 Comparar métodos (tabla de posiciones)

**Cuándo usarlo:** para decidir qué método conviene usar o para una entrega
evaluativa.

1. Pestaña **3. Comparativa y Posiciones**.
2. Elija escenario y límite de tiempo (todos los métodos reciben el **mismo**
   límite y el **mismo** validador, así que la comparación es justa).
3. Pulse **Ejecutar Comparativa**.
4. Lea la tabla: método, si es válido, violaciones duras, penalización blanda,
   huecos de estudiantes y docentes, y tiempo empleado.

Por consola el mismo análisis está disponible:

```bash
PYTHONPATH=src python3 src/evaluar.py data/instancias/I3_itiid_completo.json --limite 8 --corridas-ag 10
```

### 3.4 Extraer preferencias escritas en español (R5)

**Cuándo usarlo:** cuando docentes o coordinación expresen preferencias en texto
libre (p. ej. *"la profesora Lidia prefiere no dar clases los viernes"*).

1. Pestaña **4. Asistente LLM**.
2. Escriba (o pegue) las preferencias en el recuadro de **R5 · Extractor de
   Preferencias**.
3. Pulse **Extraer con LLM**. El sistema devuelve restricciones en JSON del tipo:
   - `no_disponible` — bloqueos de día/hora.
   - `prefiere` — preferencias blandas que desempatan.
4. **Revise cada restricción** en la tabla "Restricciones R5/R6". Solo entonces
   pulse **Agregar al modelo** para incorporarlas al optimizador.

> La revisión humana es **obligatoria**: el LLM propone, usted aprueba.

Para medir la calidad del extractor sobre el dataset anotado
(`data/preferencias_ejemplo.json`, 8 casos con 10 restricciones), pulse
**Medir F1 por Tipo**: devuelve Precision, Recall y F1 global y desglosado por
tipo de restricción.

### 3.5 Explicar conflictos y pedir cambios (R6)

**R6 hace dos cosas distintas:**

**a) Explicar conflictos.** Después de generar un horario, pulse **Explicar
Conflictos / Horario Actual**: las violaciones técnicas del validador se
traducen a lenguaje claro con sugerencias accionables. (Si la API no responde,
hay respaldo determinista: la explicación se genera siempre.)

**b) Traducir un pedido de cambio.** Escriba el pedido en lenguaje natural,
p. ej. *"el docente D01 no puede los miércoles"*, y pulse **Traducir y
Reprogramar (R2)**. El sistema lo convierte en una restricción fija, reprograma
con el mínimo de cambios posibles y vuelve a validar.

**c) Editar el horario con LLM (R6-d, experimental).** Con el mismo campo de
pedido, escriba p. ej. *"mueve Bases de Datos del martes al jueves"* y pulse
**Editar con LLM (R6-d)**:

1. El LLM recibe el horario actual y devuelve **solo las sesiones a cambiar**
   (nunca reescribe el horario completo).
2. Los cambios se aplican sobre una copia y el **validador los arbitra**:
   - *"N sesión(es) editada(s) · horario válido"* → la sábana se repinta con la
     edición y los cambios aparecen en JSON debajo del botón.
   - *"Edición no aplicada: …"* → el horario **queda intacto** (p. ej. si la
     edición proponía un docente no autorizado para la materia).
   - *"Error al consultar el LLM"* → la API no respondió; no se tocó nada.
3. Si el texto es ambiguo, el LLM puede elegir otra sesión de la misma materia:
   revise el JSON de cambios antes de exportar.

> Solo se aplican ediciones con **0 violaciones duras**. El LLM propone;
> `validador.py` aprueba o rechaza. Sin API key válida el botón solo puede
> mostrar el error (ver `data/llm.json`).

### 3.6 Exportar reportes Excel y PDF

**Cuándo usarlo:** para distribuir el horario a docentes, salones o dirección.

1. Genere primero un horario válido (ver [3.2](#32-generar-y-validar-un-horario)).
2. Pulse **Exportar Excel (.xlsx)** o **Exportar PDF (.pdf)**.
3. Ambos archivos incluyen las **4 vistas**:
   - **Sábana General ITIID** — toda la programación en una sola rejilla.
   - **Por Docente** — la carga de cada profesor.
   - **Por Grupo** — el horario de cada cohorte.
   - **Por Aula** — el uso de cada salón.

También por consola:

```bash
PYTHONPATH=src python3 src/r1_data.py --json data/instancias/I5_planeacion_20263.json --exportar-xlsx salida.xlsx
PYTHONPATH=src python3 src/r1_data.py --json data/instancias/I5_planeacion_20263.json --exportar-pdf salida.pdf
```

---

## 4. Referencia

### 4.1 Estructura del proyecto

```
horarios/
├── README.md                     # inicio rápido
├── pyproject.toml                # configuración de pytest y pyright
├── data/
│   ├── instancias/               # I1–I5 en JSON (Kit Común)
│   ├── plantilla_itiid.xlsx      # plantilla de importación
│   ├── preferencias_ejemplo.json # dataset anotado para medir R5
│   └── llm.json                  # configuración del LLM (clave privada)
├── docs/
│   ├── documentacion.md          # este documento
│   ├── como_funciona.md          # detalles internos
│   └── informe_proyecto.md       # informe académico
├── src/
│   ├── kit_comun.py              # contrato JSON, rejilla, candidatos()
│   ├── validador.py              # árbitro oficial: validar() / fitness()
│   ├── r1_data.py                # Excel ⇄ JSON, exportación Excel/PDF
│   ├── r1_planeacion.py          # adaptador del libro real de planeación
│   ├── r2_cpsat.py               # solver CP-SAT (OR-Tools)
│   ├── r3_genetico.py            # algoritmo genético
│   ├── r4_busqueda_local.py      # backtracking MRV + hill climbing
│   ├── r5_llm_extractor.py       # preferencias en español → restricciones
│   ├── r6_llm_explicador.py      # explicaciones y pedidos de cambio
│   ├── evaluar.py                # comparación de métodos / tabla de posiciones
│   ├── generar_instancias.py     # generador de instancias de ejemplo
│   ├── web_app.py                # servidor Starlette + Uvicorn
│   └── static/index.html         # interfaz web (4 pestañas)
└── tests/                        # pytest (28 pruebas)
```

### 4.2 Módulos R1–R6

| Módulo | Archivo | Responsabilidad |
| --- | --- | --- |
| Kit Común | `kit_comun.py` | Contrato JSON único, rejilla horaria, `candidatos()`. |
| Árbitro | `validador.py` | `validar()` y `fitness()` oficiales: determina validez y penalización. |
| **R1** | `r1_data.py` | Importa Excel, reporta faltantes, exporta a Excel/PDF en 4 vistas. |
| **R2** | `r2_cpsat.py` | Modelo CP-SAT (OR-Tools): el más rápido. Soporta escenarios A/B/C, reprogramación de mínimo cambio y restricciones fijas de R6. |
| **R3** | `r3_genetico.py` | Algoritmo genético con inicialización semi-constructiva, reparación de conflictos y múltiples corridas con reporte estadístico. |
| **R4** | `r4_busqueda_local.py` | Backtracking con heurística MRV + *forward checking*, reparación por mínimos conflictos y *hill climbing* con reinicios. |
| **R5** | `r5_llm_extractor.py` | Traduce preferencias en español a restricciones JSON; mide Precision/Recall/F1 por tipo. |
| **R6** | `r6_llm_explicador.py` | Explica conflictos, traduce pedidos de cambio, (solo con fines comparativos) genera horarios directos que luego pasa por el validador, y en modo experimental **R6-d** (`editar_con_llm`) propone ediciones puntuales que se aplican solo con 0 violaciones duras. |
| Evaluación | `evaluar.py`, `generar_instancias.py` | Instancias, métricas, desglose de violaciones y tabla de posiciones. |
| Web | `web_app.py`, `static/index.html` | Interfaz de usuario y API REST. |

### 4.3 Las 4 pestañas de la aplicación web

| Pestaña | Contenido |
| --- | --- |
| **1. Datos e Instancias (R1)** | Cargar instancias I1–I5 o importar Excel; ver detalle de asignaturas, docentes, salones y restricciones. |
| **2. Generador y Sábanas (R1–R4)** | Configurar método, escenario y límite; generar y validar; ver las 4 vistas; exportar Excel/PDF. |
| **3. Comparativa y Posiciones** | Ejecutar los métodos bajo las mismas condiciones y compararlos en una tabla. |
| **4. Asistente LLM (R5/R6)** | Extraer preferencias, medir F1, traducir pedidos de cambio, explicar conflictos y editar el horario con LLM (experimental R6-d). |

### 4.4 API web (endpoints)

El servidor expone una API JSON bajo `/api` (útil para integraciones):

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/` | Interfaz web. |
| GET | `/api/instancias` | Lista las instancias disponibles. |
| GET | `/api/instancia/{nombre}` | Carga una instancia. |
| GET | `/api/plantilla-excel` | Descarga la plantilla Excel. |
| POST | `/api/importar-excel` | Importa un Excel y devuelve el paquete JSON. |
| POST | `/api/resolver` | Genera y valida un horario (método, escenario, límite). |
| POST | `/api/comparar` | Ejecuta la comparativa (tabla de posiciones). |
| POST | `/api/exportar/excel` | Exporta el horario a `.xlsx`. |
| POST | `/api/exportar/pdf` | Exporta el horario a `.pdf`. |
| POST | `/api/r5/extraer` | Extrae restricciones de texto en español. |
| POST | `/api/r5/evaluar-f1` | Mide F1 del extractor sobre el dataset anotado. |
| POST | `/api/r6/traducir` | Traduce un pedido de cambio y reprograma. |
| POST | `/api/r6/editar` | Edición directa propuesta por el LLM (R6-d): devuelve `{aplicada, paquete, cambios, reporte}`; solo aplica con 0 violaciones duras. |
| POST | `/api/r6/explicar` | Explica las violaciones del validador. |

### 4.5 Formato de la instancia JSON (Kit Común)

Toda la información del sistema vive en **un solo contrato JSON**:

```json
{
  "version": "1.0",
  "id": "I5",
  "nombre": "Planeación ITI Aula 2026-3",
  "docentes": [
    { "id": "LIDIA", "nombre": "Lidia",
      "franjas": [{ "dias": [1,2,3,4,5], "inicio": "07:00", "fin": "09:00" }] }
  ],
  "asignaturas": [
    { "id": "ITIID-1-1-05", "nombre": "FUNDAMENTOS DE PROGRAMACIÓN",
      "horas_semanales": 4, "docentes": ["LIDIA"], "grupo": "ITIID 1-1",
      "salones": ["A-ITIID-1-1"],
      "franjas": [{ "dias": [1,2,3,4,5], "inicio": "07:00", "fin": "18:00" }] }
  ],
  "salones": [
    { "id": "A-ITIID-1-1", "nombre": "Aula ITIID 1-1", "capacidad": 40,
      "franjas": [{ "dias": [1,2,3,4,5], "inicio": "07:00", "fin": "18:00" }] }
  ],
  "asignaciones": []
}
```

Campos adicionales posibles: `asignaciones_manual` (horario de referencia manual),
`pedido_cambio` (pedido de cambio en texto) y `restricciones` (salida de R5/R6).

Convenciones:

- **Días**: `1=lunes … 7=domingo`.
- **Horas**: bloques de 1 hora que empiezan en punto (`07:00`, `08:00`…).
- **Franja**: `{"dias": [...], "inicio": "HH:00", "fin": "HH:00"}`; `fin` es
  exclusiva (una franja 07:00–09:00 ocupa 07:00 y 08:00).
- **`asignaciones`**: se deja vacío al importar; solo R2/R3/R4 lo llenan.

### 4.6 Formato de la plantilla Excel

Tres hojas obligatorias con sus columnas:

| Hoja | Columnas | Notas |
| --- | --- | --- |
| `docentes` | `id`, `nombre`, `franjas` | `franjas` en texto, p. ej. `L-V 07:00-09:00`. |
| `asignaturas` | `id`, `nombre`, `horas_semanales`, `franjas` | `horas_semanales` debe ser numérico. Columnas opcionales: `docentes`, `grupo`, `salones`. |
| `salones` | `id`, `nombre`, `capacidad`, `franjas` | `capacidad` numérica. |

Códigos de día aceptados: `L LU LUN LUNES`, `M MA MAR MARTES`, `X MI MIE
MIÉRCOLES`, `J JU JUE JUEVES`, `V VI VIE VIERNES`, `S SA SAB SÁBADO`,
`D DO DOM DOMINGO`. Rangos: `L-V`, listas: `LUN,MIÉ`, o sin días (aplica de
lunes a viernes).

### 4.7 Instancias incluidas (I1–I5)

| Archivo | Descripción |
| --- | --- |
| `I1_itc2007.json` | Benchmark ITC-2007 (26 sesiones). |
| `I2_itiid_cuatrimestre.json` | ITIID 7.º cuatrimestre (21 sesiones). |
| `I3_itiid_completo.json` | ITIID completo (46 sesiones). |
| `I4_cambio.json` | Escenario de cambio: docente D01 sin cierta asignatura (21 sesiones), para medir estabilidad/reprogramación. |
| `I5_planeacion_20263.json` | Planeación 2026-3 con datos reales anonimizados (la más completa). |

Todas están anonimizadas (`D01`, `Docente 01`, `A-101`…).

### 4.8 Línea de comandos (CLI)

```bash
# Comparar todos los métodos sobre una instancia
PYTHONPATH=src python3 src/evaluar.py <instancia.json> \
    [-e A|B|C] [--limite 10] [--corridas-ag 10] [--llm] [--salida reporte.json]

# Resolver con CP-SAT
PYTHONPATH=src python3 src/r2_cpsat.py <instancia.json> \
    [-e A|B|C] [--limite 15] [--reprogramar] [--restricciones r6.json] [--salida out.json]

# R1: Excel ⇄ JSON y exportación
PYTHONPATH=src python3 src/r1_data.py --excel datos.xlsx --json salida.json
PYTHONPATH=src python3 src/r1_data.py --json horario.json --exportar-xlsx out.xlsx
PYTHONPATH=src python3 src/r1_data.py --json horario.json --exportar-pdf out.pdf
PYTHONPATH=src python3 src/r1_data.py --plantilla plantilla.xlsx

# R6: explicar o pedir un cambio
PYTHONPATH=src python3 src/r6_llm_explicador.py <instancia.json> --explicar
PYTHONPATH=src python3 src/r6_llm_explicador.py <instancia.json> "el docente D01 no puede los miércoles" --salida out.json
```

### 4.9 Pruebas automatizadas

```bash
python3 -m pytest -v        # 28 pruebas
```

La configuración vive en `pyproject.toml` (`pythonpath = ["src"]`,
`testpaths = ["tests"]`). Ejecute las pruebas antes de modificar el sistema.

---

## 5. Explicación

### 5.1 Kit Común y el validador como árbitro

Todo el sistema gira alrededor de **un solo contrato JSON** (el Kit Común) y un
**único validador** (`src/validador.py`). Ningún módulo tiene su propia
estructura de datos ni su propia idea de qué es un horario válido.

Esto garantiza que la comparación entre métodos sea **justa**: CP-SAT, el
algoritmo genético y la búsqueda local se evalúan con exactamente las mismas
reglas, y el horario que usted reciba siempre pasó por el mismo árbitro.

Regla de oro:

- **R1 traduce** el Excel y nunca decide asignaciones.
- **R2 / R3 / R4** son los únicos que llenan `asignaciones`.
- **El validador es el árbitro**: válido o inválido, sin excepciones.
- **El LLM nunca escribe el JSON final.**

### 5.2 Restricciones duras vs. penalización blanda

**Restricciones duras** (se incumplen = horario inválido):

1. Cero cruces de **docente** (un profesor no da dos clases a la vez).
2. Cero cruces de **salón** (un aula no aloja dos clases a la vez).
3. Cero cruces de **asignatura/grupo** (y sin traslape entre asignaturas de la
   misma cohorte).
4. Solo se usan **disponibilidades** de docente, salón y asignatura, y docentes
   autorizados para cada asignatura.
5. **Cobertura exacta** de las horas semanales de cada asignatura.

**Penalización blanda** (medida solo cuando el horario ya es válido): los
**huecos** o horas muertas en la jornada de cada asignatura y de cada docente.
Un horario con 0 huecos es compacto; con huecos, alguien espera entre clases.

$$F = w_{\text{est}} \cdot \text{huecos de estudiantes} + w_{\text{doc}} \cdot \text{huecos de docentes}$$

Menor penalización = mejor horario. En las instancias de ejemplo, CP-SAT alcanza
penalización 0 (ver `informe_proyecto.md`).

### 5.3 Escenarios A, B y C

Los escenarios cambian el peso relativo entre la jornada del estudiante y la del
docente:

| Escenario | Peso estudiantes | Peso docentes | Ideal cuando… |
| :---: | :---: | :---: | --- |
| **A** | 20 | 5 | Prioriza la compacidad de los estudiantes. |
| **B** | 5 | 20 | Prioriza la compacidad de los docentes. |
| **C** | 10 | 10 | Equilibrado (por defecto). |

### 5.4 Por qué el LLM nunca asigna clases

Los modelos de lenguaje son buenos con **texto**, no con **restricciones
combinatorias**: al pedirles directamente un horario completo tienden a omitir
horas semanales, ignorar disponibilidades o generar cruces, y el error crece con
el número de sesiones.

Por eso el LLM se usa solo donde aporta:

- **R5** — traduce preferencias en español a restricciones JSON (con revisión
  humana obligatoria).
- **R6** — explica conflictos ya detectados y traduce pedidos de cambio a
  restricciones fijas que luego reprograma el optimizador.

Incluso el modo comparativo de R6 (generar un horario "directo" con el LLM) se
somete al mismo validador, y los resultados confirman que no garantiza
factibilidad. El motor de optimización y el validador siguen siendo
obligatorios.

### 5.5 Ética, privacidad y supervisión humana

1. **Anonimización**: todos los identificadores y nombres en `data/instancias/`
   están anonimizados. Ningún dato personal real de docentes se envía a un LLM
   externo sin autorización.
2. **Autorización institucional**: usar disponibilidades reales o horarios
   históricos requiere autorización de la dirección del programa.
3. **Supervisión humana (*human-in-the-loop*)**: las restricciones de R5 y las
   sugerencias de R6 **requieren confirmación de una persona**. Ninguna decisión
   que afecte la jornada docente se aplica automáticamente.
4. **Clave de API**: se guarda en `data/llm.json` y no debe imprimirse ni
   versionarse. Ver [6](#6-preguntas-frecuentes-y-solución-de-problemas).

---

## 6. Preguntas frecuentes y solución de problemas

**La aplicación web no arranca / error de módulos.**
Ejecútela con `PYTHONPATH=src python3 src/web_app.py`. Sin esa variable Python
no encuentra los módulos de `src/`.

**Error de dependencia (`ModuleNotFoundError`).**
Instale las dependencias: `pip install pandas openpyxl ortools starlette
uvicorn reportlab`.

**"Faltantes" al importar el Excel.**
Revise que las tres hojas (`docentes`, `asignaturas`, `salones`) tengan sus
columnas obligatorias exactamente con ese nombre y que `horas_semanales` y
`capacidad` sean numéricos. Descargue de nuevo la plantilla oficial.

**"Día no reconocido" o "hora no válida" en las franjas.**
Use los códigos `L M X J V S D` (o nombres de día) y horas en punto
(`07:00`, no `07:30`).

**El botón de exportar está desactivado.**
Primero genere un horario válido en la pestaña 2; la exportación solo está
disponible sobre un resultado validado.

**Las funciones del LLM no responden.**
Verifique `data/llm.json` (`api_key`, `base_url`, `modelo`). Sin configuración,
R6 sigue funcionando con su **respaldo determinista** (explicaciones sin LLM);
R5 sí requiere API u Ollama. **No suba `data/llm.json` a repositorios públicos.**

**¿El sistema modifica mi horario actual sin avisar?**
No. En modo reprogramación conserva las asignaciones previas y cambia lo
mínimo necesario; el resultado siempre se muestra antes de exportarse.

**¿Puedo confiar en las restricciones que genera el LLM?**
Solo tras revisarlas. La métrica F1 del extractor está disponible en la pestaña
4 para que sepa cuán confiable es el modelo que está usando.

---

*Documentación generada para el proyecto "Sistema Inteligente para la
Generación de Horarios de ITIID". Para resultados experimentales completos y la
formulación matemática, consulte [`informe_proyecto.md`](informe_proyecto.md).*
