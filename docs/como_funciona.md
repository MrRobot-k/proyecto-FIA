# Cómo funciona el proyecto

Sistema Inteligente de Generación de Horarios para ITIID. Este documento explica qué hace cada pieza, cómo se conectan y dónde vive cada dato.

---

## 1. Idea central: el Kit Común

Todo el sistema gira alrededor de **un solo contrato JSON**. Ningún módulo inventa su propia estructura.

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

### Regla de oro

- **R1 traduce** el Excel y **nunca decide** asignaciones: siempre deja `asignaciones: []`.
- **R2 / R3 / R4** son los únicos que llenan `asignaciones`.
- **El validador (`validador.py`) es el árbitro**: válido o inválido, sin excepciones.
- **El LLM nunca escribe el JSON final**. Solo extrae restricciones (R5) o explica (R6), y en el modo comparativo se somete al mismo validador. La única excepción es el modo experimental **R6-d** (`editar_con_llm`), donde el LLM propone ediciones puntuales que **siempre pasan por el validador**: si dejan violaciones duras, no se aplican.

### Franjas horarias

Una franja es `{"dias": [..], "inicio": "HH:00", "fin": "HH:00"}`.

- Los días son enteros: `1=lunes … 7=domingo`.
- Las horas son **bloques de 1 hora** que empiezan en punto (`07:00`, `08:00`…). El validador rechaza `07:30`.
- `disponibilidad(entidad)` convierte las franjas en `{dia: {horas}}`, que es lo que usan el solver y el validador.

---

## 2. Flujo general

```
Excel / instancia JSON
        │
        ▼
┌───────────────────┐
│ R1 · r1_data.py   │  Excel → JSON base (docentes, asignaturas, salones, asignaciones=[])
│    r1_planeacion  │  adaptador para el libro real de planeación
└─────────┬─────────┘
          │  Kit Común
          ▼
┌───────────────────┐
│ kit_comun.py      │  contrato, franjas, disponibilidad, candidatos()
└─────────┬─────────┘
          │  dominio de candidatos
          ├───────────────┬────────────────┐
          ▼               ▼                ▼
     R2 CP-SAT       R3 Genético      R4 Búsqueda local
          └───────────────┴────────────────┘
                          │  asignaciones
                          ▼
                 ┌─────────────────┐
                 │ validador.py    │  duras + penalización blanda
                 └────────┬────────┘
                          │
              ┌───────────┴───────────┐
              ▼                       ▼
        evaluar.py               web_app.py
     métricas y tabla          interfaz y descargas
       de posiciones
              ▲
              │ restricciones
        R5 / R6 (LLM)
```

---

## 3. Estructura de carpetas

```
horarios/
├── 20263 PlaneaciónITIAula.xlsx   # libro real de origen
├── data/
│   ├── instancias/                # I1–I5 (JSON del Kit Común)
│   ├── llm.json                   # configuración del LLM (API key)
│   ├── preferencias_ejemplo.json  # dataset anotado para métricas de R5
│   └── plantilla_itiid.xlsx       # plantilla Excel simple
├── docs/
│   ├── informe_proyecto.md        # informe académico
│   └── como_funciona.md           # este documento
├── src/                           # todo el código
└── tests/                         # pruebas automatizadas
```

---

## 4. Módulo por módulo

### 4.1 `kit_comun.py` — el contrato y la rejilla

El pegamento de todo el sistema. No decide horarios; solo describe qué es válido.

| Función | Qué hace |
| --- | --- |
| `cargar_paquete(ruta)` / `guardar_paquete(paquete, ruta)` | Leen y escriben el JSON con UTF-8. |
| `bloques_franja(franja)` | Devuelve las horas completas contenidas en una franja. |
| `disponibilidad(entidad)` | Convierte franjas en `{dia: {horas}}`. |
| `candidatos(paquete, restricciones)` | Genera el **dominio**: cada combinación válida `asignatura × docente × salón × día × hora`. Filtra por disponibilidad de los tres, por docentes autorizados, por `salones` permitidos y por restricciones `no_disponible`. |
| `claves_conflicto(candidato)` | Las tres claves duras de una sesión: `(docente, día, hora)`, `(salón, día, hora)`, `(asignatura, día, hora)`. |
| `PESOS` | Escenarios: `A = estudiantes (20,5)`, `B = docentes (5,20)`, `C = equilibrio (10,10)`. |

`candidatos()` es la base compartida por R2, R3 y R4: los tres optimizan sobre **el mismo dominio**, por eso sus resultados son comparables.

> Nota de implementación: si una asignatura trae `"salones": [...]`, solo se consideran esos salones. En el libro de planeación cada grupo queda restringido a su propia aula.

---

### 4.2 `validador.py` — el árbitro oficial

`validar(paquete, pesos)` recorre las asignaciones y devuelve:

```python
{
  "valido": bool,
  "violaciones_duras": [str, ...],
  "penalizacion_blanda": int
}
```

**Restricciones duras** (cualquiera invalida el horario):

1. IDs existentes: asignatura, docente y salón deben estar en el paquete.
2. Día entre 1 y 7 e inicio en formato `HH:00`.
3. El docente debe estar autorizado para esa asignatura.
4. Cero cruces de docente, salón o asignatura en el mismo día y hora.
5. Docente, salón y asignatura deben estar disponibles en ese día y hora.
6. Cada asignatura debe tener exactamente `horas_semanales` sesiones programadas.

**Penalización blanda**: horas muertas entre la primera y la última clase del día.

```
huecos(O) = max(O) - min(O) + 1 - |O|
penal = w_estudiantes · Σ huecos(asignaturas) + w_docentes · Σ huecos(docentes)
```

`fitness(paquete)` convierte el reporte en un solo número para R3/R4:

```
fitness = -(10_000 · violaciones_duras + penalizacion_blanda)
```

Cuanto mayor, mejor. Así los métodos heurísticos nunca prefieren una solución inválida.

---

### 4.3 `r1_data.py` — importar, validar y exportar

Es el R1 clásico, para la **plantilla simple** (`docentes`, `asignaturas`, `salones` como hojas de Excel).

| Función | Qué hace |
| --- | --- |
| `parse_franja("L-V 07:00-09:00")` | Convierte texto a franjas JSON. Acepta `L-V`, `LUN,MIÉ`, `Lunes a Viernes`, varios rangos con `;`. |
| `cargar_excel(ruta)` | Lee las hojas obligatorias y valida que existan las columnas. |
| `validar(datos)` | Revisa IDs vacíos/duplicados, franjas, números y docentes inexistentes. Devuelve lista de errores. |
| `estructurar(datos)` | Convierte filas crudas en el JSON base con franjas ya parseadas. |
| `procesar(ruta_excel, ruta_json)` | Pipeline completo: detecta el libro, valida, estructura y exporta. |
| `revisar_faltantes(paquete)` | Revisión cruzada: docentes que no existen, asignaturas sin candidatos o con menos bloques que horas. |
| `_preparar_vistas(paquete)` | Genera las 4 vistas oficiales: sábana general, por docente, por grupo y por aula. |
| `exportar_excel_horarios` / `exportar_pdf_horarios` | Escriben esas vistas a `.xlsx` (openpyxl) o `.pdf` (reportlab). |
| `exportar_plantilla_excel` | Genera la plantilla simple de ejemplo. |

**Detección automática**: si el libro trae las hojas `Matriz` y `DisponibilidadProfeores`, `procesar()` delega en `r1_planeacion.py`. Si no, usa la ruta clásica. Así el mismo botón de importación sirve para ambos formatos.

Importante: `pd.read_excel(..., sheet_name=None)` usa `header=0` por defecto; el adaptador lee con `header=None` porque el libro real no tiene una fila de encabezado fija.

---

### 4.4 `r1_planeacion.py` — adaptador del libro real

Traduce el Excel institucional (`20263 PlaneaciónITIAula.xlsx`) al Kit Común.

**De dónde sale cada cosa**

| Origen | Destino |
| --- | --- |
| Hoja `Matriz `: fila de grupo (`ITIID 1-1`, `ITIID 7-2`…) y filas de materia | `asignaturas` (nombre, horas, grupo) |
| Columnas de docentes de `Matriz ` (marcadas con horas) | `asignaturas[].docentes` y `docentes` |
| Hoja `DisponibilidadProfeores`: fila de ventana por docente (`7:00 - 8:50`) | `docentes[].franjas` |
| Un aula por grupo | `salones` + `asignaturas[].salones` |

**Reglas del adaptador**

- `_ventana("7:00 - 8:50")` → `07:00–09:00` (redondea a horas completas). Un docente sin ventana queda con lunes–viernes 07:00–18:00.
- Cada materia se restringe a **su** aula: `salones: ["A-ITIID-1-1"]`.
- Las materias sin docente en la Matriz (típicamente Inglés, que se agenda en otra hoja) **se omiten** y se listan en `advertencias`.
- La fila `Inmersión` se ignora porque no tiene grupo/aula.
- No se importan las asignaciones del libro: el sistema las vuelve a calcular.

Con el libro actual genera **9 grupos, 63 materias con docente, 23 docentes y 279 horas**. Las 9 materias de Inglés quedan como advertencia.

---

### 4.5 `r2_cpsat.py` — solver CP-SAT (R2)

Modelo exacto con OR-Tools.

**Variables**: un `BoolVar` por cada candidato viable de cada asignatura.

**Restricciones duras**

- `sum(variables de la asignatura) == horas_semanales` (cobertura exacta).
- `AddAtMostOne` sobre cada grupo de conflicto: docente, salón y asignatura en `(día, hora)`.
- Si la asignatura tiene `grupo`, también se agrupa por cohorte: dos materias del mismo grupo no pueden coincidir.

**Objetivo blando**

- Calcula los huecos diarios de estudiantes y docentes con `_hueco_dia` y los pondera según el escenario (`A/B/C`).
- Si hay restricciones `prefiere`, agrega un pequeño desempate para respetarlas.
- En modo `reprogramar`, penaliza mover sesiones previas con `PESO_CAMBIO = 5000`.

**Parámetros**: `escenario`, `limite_seg`, `reprogramar`, `restricciones`.

**Salida**: lista de asignaciones ordenadas por día y hora. Si no hay solución, lanza `RuntimeError`.

Es el método más rápido y el que se usa por defecto en la interfaz.

---

### 4.6 `r3_genetico.py` — algoritmo genético (R3)

Busca sobre el mismo dominio de candidatos.

**Representación**: un cromosoma es una tupla de índices; un gen por cada sesión requerida (`asignatura`, `k`).

**Componentes**

- **Inicialización**: mitad de la población semi-constructiva (evita choques), mitad aleatoria.
- **Fitness**: `validador.fitness` con penalización extra de 10 000 por choque de cohorte.
- **Selección**: torneo de tamaño configurable.
- **Cruce**: uniforme o de un punto.
- **Mutación**: cambia un gen al azar.
- **Reparación**: reubica genes en conflicto eligiendo el candidato con menos choques.
- **Elitismo**: conserva los dos mejores.
- **N corridas** (10 por defecto) con estadísticas: mejor/peor/media/desviación de fitness, corridas válidas y tiempo.

La semilla permite reproducibilidad. Devuelve el paquete con la mejor solución encontrada.

---

### 4.7 `r4_busqueda_local.py` — MRV + reparación + hill climbing (R4)

Combina tres técnicas:

1. **Backtracking MRV** con *forward checking*: elige primero la variable con menos valores posibles y descarta ramas donde una asignatura ya no tiene bloques distintos suficientes. Acota nodos y ramificación para no explotar.
2. **Construcción voraz** como respaldo: llena primero los slots más restringidos y, si no hay candidato libre, elige el de menos conflictos.
3. **Reparación por mínimos conflictos**: reubica las sesiones que chocan.
4. **Hill climbing con reinicios**: acepta solo vecinos estrictamente mejores; los vecinos intercambian bloque, salón o reasignan un candidato.

Es muy rápido y suele empatar con CP-SAT en instancias pequeñas.

---

### 4.8 `r5_llm_extractor.py` — preferencias en español → restricciones (R5)

Convierte texto libre en restricciones estructuradas:

```
"El docente Lidia no puede los miércoles de 10 a 12, prefiere las mañanas"
        ↓
[
  {"tipo": "no_disponible", "docente": "LIDIA", "dias": [3], "inicio": "10:00", "fin": "12:00"},
  {"tipo": "prefiere",      "docente": "LIDIA", "dias": [1,2,3,4,5], "inicio": "07:00", "fin": "12:00"}
]
```

**Configuración del LLM** por prioridad:

1. Argumentos de la función.
2. Variables de entorno: `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODELO`.
3. `data/llm.json`.
4. Ollama local en `http://localhost:11434/v1` con `llama3.1`.

`data/llm.json` del proyecto apunta a la API compatible de Gemini:

```json
{ "api_key": "…", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "modelo": "gemini-2.5-flash" }
```

**Normalización**: limpia bloques ```json, acepta el objetivo anidado (`{"objetivo": {"docente": "D1"}}`), valida tipo, días y horas.

**Métricas**: `metricas()`, `metricas_por_tipo()` y `evaluar_extraccion()` calculan precisión, recall y F1 globales y por tipo contra `data/preferencias_ejemplo.json`.

**Nunca decide horarios**: solo produce restricciones que una persona revisa antes de pasarlas al optimizador.

---

### 4.9 `r6_llm_explicador.py` — explicar y traducir pedidos (R6)

Tres funciones:

1. **`explicar(reporte, paquete)`**: manda las violaciones del validador al LLM para que las explique en español con sugerencias. Si la API falla, usa un resumen determinista (el pipeline no se cae).
2. **`traducir_pedido(pedido, paquete)`**: traduce un pedido de cambio a una restricción fija. Tiene una versión determinista por reglas (nombres, días y horas) y otra con LLM (`traducir_pedido_llm`) que cae a la determinista si falla.
3. **`generar_horario_llm(...)`**: le pide al LLM un horario completo, lo valida y, si hay errores, itera enviándole las violaciones (rondas de corrección). Es **solo comparativo**: sirve para demostrar que un LLM solo no garantiza factibilidad.
4. **`editar_con_llm(pedido, paquete)`** *(experimental, R6-d)*: le pide al LLM que devuelva **solo las sesiones a cambiar** según tu pedido en español (`_parsear_ediciones` → `aplicar_ediciones`, sobre copia profunda). La edición **se aplica solo si `validar()` da 0 violaciones duras**; si la API falla, se propaga el error y el horario queda intacto. La UI la expone como el botón **"Editar con LLM"** de la pestaña 4 (`POST /api/r6/editar`).

---

### 4.10 `evaluar.py` — métricas y tabla de posiciones

- `evaluar_horario()`: valida y calcula violaciones por tipo, huecos de estudiantes y docentes, porcentaje de preferencias cumplidas, sesiones movidas/conservadas y tiempo.
- `comparar_metodos_instancia()`: ejecuta Horario Manual (si existe), CP-SAT, Genético, Búsqueda Local y opcionalmente LLM directo, todos con el mismo escenario y límite.
- `ordenar_tabla_posiciones()`: válidos primero, luego menos violaciones duras, luego menor penalización blanda, luego menor tiempo.

Es la fuente de la tabla comparativa de la pestaña 3 de la web y del informe.

---

### 4.11 `generar_instancias.py` — instancias de ejemplo

Genera `I1`–`I4`, la plantilla Excel y el dataset de preferencias:

- **I1**: benchmark tipo ITC-2007 (6 docentes, 8 cursos, 4 aulas).
- **I2**: 7.º cuatrimestre ITIID con horario manual de referencia.
- **I3**: ITIID completo (varios grupos).
- **I4**: escenario de cambio/reprogramación (un docente deja de estar disponible).

`I5` no lo genera este script: sale del libro real con `r1_data.procesar()`.

---

### 4.12 `web_app.py` + `static/index.html` — la interfaz

Starlette + Uvicorn. `SÁBANA`, vistas y descargas vienen de R1.

| Endpoint | Función |
| --- | --- |
| `GET /api/instancias` | Lista las instancias de `data/instancias/` y los casos de preferencias. |
| `GET /api/instancia/{nombre}` | Carga un paquete, revisa faltantes y prepara vistas si ya tiene asignaciones. |
| `GET /api/plantilla-excel` | Descarga la plantilla simple. |
| `POST /api/importar-excel` | Sube un `.xlsx` y devuelve el paquete Kit Común (detecta el libro real). |
| `POST /api/resolver` | Ejecuta el método elegido (`cpsat`, `genetico`, `busqueda_local`, `manual`, `llm_directo`) y devuelve paquete, métricas y vistas. |
| `POST /api/comparar` | Corre todos los métodos y devuelve la tabla de posiciones. |
| `POST /api/exportar/excel` · `/pdf` | Descarga el horario en `.xlsx` o `.pdf`. |
| `POST /api/r5/extraer` · `/evaluar-f1` | Extrae restricciones y calcula métricas de R5. |
| `POST /api/r6/traducir` · `/explicar` | Traduce pedidos y explica conflictos. |

**Pestañas de la interfaz**

1. **Datos e Instancias (R1)**: elegir I1–I5, subir Excel, ver entidades cargadas.
2. **Generador y Sábanas (R1–R4)**: escenario, método, límite de tiempo, resolver y ver las 4 vistas.
3. **Comparativa y Posiciones**: correr todos los métodos con el mismo validador y comparar.
4. **Asistente LLM (R5/R6)**: extraer preferencias, evaluar F1, traducir pedidos, explicar conflictos y editar el horario con LLM (experimental R6-d).

---

## 5. Instancia I5 (datos reales)

`data/instancias/I5_planeacion_20263.json` se genera con:

```bash
PYTHONPATH=src python3 - <<'EOF'
import r1_data
r1_data.procesar("20263 PlaneaciónITIAula.xlsx", "data/instancias/I5_planeacion_20263.json")
EOF
```

Contenido: 9 grupos, 63 materias con docente, 23 docentes, 279 horas, 1 aula por grupo.

Comportamiento verificado:

- `revisar_faltantes()` → sin advertencias.
- CP-SAT → válido en ~1 s, 0 violaciones duras, penalización blanda 0.
- Las 9 materias de Inglés se omiten porque la Matriz no les asigna docente.

---

## 6. Pruebas

```bash
python3 -m pytest -q
```

Cubren:

- `tests/test_r1.py`: franjas, validación, importación, exportación y el adaptador del libro real.
- `tests/test_sistema.py`: R1→PDF/Excel, R2 (escenarios y reprogramación), R3 (10 corridas), R4, R5 (métricas), R6 (traductor y modo directo simulado), R6-d (edición directa por LLM, con `llamar_llm` simulado) y flujo completo de la web.

---

## 7. Ejecución

```bash
# Web (http://127.0.0.1:8000)
PYTHONPATH=src python3 src/web_app.py

# Comparar métodos por consola
PYTHONPATH=src python3 src/evaluar.py data/instancias/I5_planeacion_20263.json --limite 8

# Resolver una instancia con CP-SAT
PYTHONPATH=src python3 src/r2_cpsat.py data/instancias/I5_planeacion_20263.json --limite 30
```

Dependencias: `pandas`, `openpyxl`, `ortools`, `starlette`, `uvicorn`, `reportlab`.

---

## 8. Invariantes que no se deben romper

1. R1 **no** escribe asignaciones.
2. Todos los métodos comparten `kit_comun.candidatos()` y `validador.validar()`.
3. Las horas son bloques de 1 hora con inicio `HH:00`.
4. El LLM no modifica el JSON final; solo propone restricciones o texto.
5. La API key vive en `data/llm.json` (o variables de entorno) y no se imprime ni se versiona.
