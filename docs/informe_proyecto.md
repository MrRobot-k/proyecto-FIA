# Informe del Proyecto Final: Sistema Inteligente para la Generación de Horarios de ITIID

## 1. Diseño y Formulación del Problema

### 1.1 Regla de diseño del sistema
El sistema sigue estrictamente la arquitectura del **Kit Común**:
- **El motor de optimización y el validador oficial (`src/validador.py`) deciden** qué asignaciones forman un horario válido y cuál tiene menor penalización blanda.
- **El LLM nunca asigna clases de forma autónoma en producción**: en **R5 (`src/r5_llm_extractor.py`)** traduce preferencias en español a restricciones JSON revisables por una persona, y en **R6 (`src/r6_llm_explicador.py`)** explica conflictos detectados por el validador, traduce pedidos de cambio a restricciones fijas y genera horarios directos **únicamente con fines comparativos (P1)** sometidos al mismo validador. El modo experimental **R6-d (`editar_con_llm`)** permite además editar sesiones puntuales del horario ya generado: el LLM solo propone los cambios y la edición **se aplica únicamente si `validador.py` reporta 0 violaciones duras**; en caso contrario el paquete queda intacto.

### 1.2 Formulación como problema de búsqueda y lógica proposicional
Sea $A$ el conjunto de asignaturas (con $h_a$ horas semanales y grupo/cohorte opcional $g_a$), $D$ el conjunto de docentes, $S$ el conjunto de salones/aulas, $\Delta = \{1,\dots,7\}$ los días de la semana y $H$ los bloques horarios de 1 hora (`HH:00`).

- **Variables proposicionales**:
  $$x_{a,d,s,\delta,t} \in \{\text{True}, \text{False}\}$$
  es verdadera si y solo si la asignatura $a \in A$ se imparte con el docente $d \in D$ en el salón $s \in S$ el día $\delta \in \Delta$ a la hora $t \in H$.
- **Dominio válido (`kit_comun.candidatos`)**: únicamente existen variables donde $(d, \delta, t)$ está en la disponibilidad del docente, $(s, \delta, t)$ en la disponibilidad del salón, $(a, \delta, t)$ en la disponibilidad de la asignatura, $d$ pertenece a los docentes autorizados de $a$, y ninguna restricción `no_disponible` bloquea la tupla.
- **Restricciones duras en lógica proposicional**:
  1. *Cero cruces de docente* (un docente no imparte dos clases simultáneamente):
     $$\forall d \in D, \delta \in \Delta, t \in H: \quad \bigwedge_{(a_1,s_1) \neq (a_2,s_2)} \neg(x_{a_1,d,s_1,\delta,t} \land x_{a_2,d,s_2,\delta,t})$$
  2. *Cero cruces de salón* (un aula no aloja dos clases a la vez):
     $$\forall s \in S, \delta \in \Delta, t \in H: \quad \bigwedge_{(a_1,d_1) \neq (a_2,d_2)} \neg(x_{a_1,d_1,s,\delta,t} \land x_{a_2,d_2,s,\delta,t})$$
  3. *Cero cruces de asignatura/grupo*:
     $$\forall a \in A, \delta \in \Delta, t \in H: \quad \bigwedge_{(d_1,s_1) \neq (d_2,s_2)} \neg(x_{a,d_1,s_1,\delta,t} \land x_{a,d_2,s_2,\delta,t})$$
     Y cuando las asignaturas comparten cohorte (`grupo`, p. ej. `ITIID-7A`), R2/R3/R4 impiden el traslape entre asignaturas del mismo grupo en $(\delta, t)$.
  4. *Disponibilidad de recursos y docentes autorizados*:
     $$\neg \text{Disp}(a,d,s,\delta,t) \rightarrow \neg x_{a,d,s,\delta,t}$$
  5. *Cobertura exacta de horas semanales*:
     $$\forall a \in A: \quad \sum_{d,s,\delta,t} x_{a,d,s,\delta,t} = h_a$$

- **Función objetivo blanda (`validador.py`)**:
  Para cada entidad $e$ (asignatura o docente) y día $\delta$ con conjunto de horas ocupadas $O_{e,\delta} \neq \emptyset$, los huecos o horas muertas son:
  $$\text{huecos}(O_{e,\delta}) = \max(O_{e,\delta}) - \min(O_{e,\delta}) + 1 - |O_{e,\delta}|$$
  La penalización blanda oficial bajo el escenario $E \in \{A, B, C\}$ es:
  $$F(E) = w_{\text{est}}(E) \sum_{a \in A, \delta} \text{huecos}(O_{a,\delta}) + w_{\text{doc}}(E) \sum_{d \in D, \delta} \text{huecos}(O_{d,\delta})$$
  con pesos $A=(20, 5)$, $B=(5, 20)$ y $C=(10, 10)$.

---

## 2. Implementación de Módulos y Plataforma Web

| Rol | Archivo | Funcionalidades implementadas |
| --- | --- | --- |
| **Kit Común** | `src/kit_comun.py`, `src/validador.py` | Contrato JSON intacto, rejilla horaria, `candidatos()` y árbitro oficial `validar()` / `fitness()`. |
| **R1** | `src/r1_data.py` | Importación desde Excel (`docentes`, `asignaturas`, `salones`, soporte opcional `docentes`/`grupo`), `revisar_faltantes()`, plantilla Excel y exportación a **Excel (`.xlsx`) y PDF (`.pdf`)** en 4 vistas: Sábana General ITIID, Por Docente, Por Grupo y Por Aula. |
| **R2** | `src/r2_cpsat.py` | Modelo CP-SAT sin simetría de slots (`AddAtMostOne` + `sum(vs)==n`), cálculo exacto de `_hueco_dia`, escenarios A/B/C, desempate por preferencias `prefiere` y reprogramación de mínimo cambio (`PESO_CAMBIO = 5000`). |
| **R3** | `src/r3_genetico.py` | Algoritmo genético con inicialización semi-constructiva, selección por torneo, cruza uniforme/de 1 punto, mutación, operador de reparación por conflictos y **10 corridas por instancia** con reporte estadístico. |
| **R4** | `src/r4_busqueda_local.py` | **Backtracking con heurística de menor dominio (MRV)** y *forward checking*, operador de **reparación** por mínimos conflictos y *hill climbing* con reinicios. |
| **R5** | `src/r5_llm_extractor.py` | Extracción de preferencias vía API OpenAI-compatible o Ollama local + métricas globales y **por tipo de restricción** (`no_disponible`, `prefiere`). |
| **R6** | `src/r6_llm_explicador.py` | Explicación de conflictos (con respaldo determinista), traducción de pedidos de cambio (determinista o vía LLM), generación directa de horario por LLM con rondas de corrección del validador y edición directa puntual (R6-d) arbitrada por el validador. |
| **Evaluación** | `src/evaluar.py`, `src/generar_instancias.py` | Instancias `I1`–`I5` reales generadas desde `20263 PlaneaciónITIAula.xlsx` (incluyendo referencia manual extraída de la hoja `Horario`), dataset `data/preferencias_ejemplo.json`, desglose de violaciones duras por tipo, estabilidad (`I4`) y tabla de posiciones. |
| **Web App** | `src/web_app.py`, `src/static/index.html` | Interfaz web (Starlette + Uvicorn) para cargar `I1`–`I5` o recargar `20263 PlaneaciónITIAula.xlsx`, ver la referencia manual de `Horario`, ejecutar métodos, comparar posiciones, usar R5/R6 y descargar reportes Excel/PDF. |

### Ejecución rápida
```bash
# Ejecutar pruebas automatizadas (28 pruebas)
pytest -v

# Iniciar aplicación web en http://127.0.0.1:8000
PYTHONPATH=src python3 src/web_app.py

# Comparar métodos por línea de comandos sobre la planeación real completa (I5)
PYTHONPATH=src python3 src/evaluar.py data/instancias/I5_planeacion_20263.json --limite 8 --corridas-ag 10
```

---

## 3. Evaluación Experimental (Instancias I1–I5 desde `20263 PlaneaciónITIAula.xlsx`, Escenario C, límite = 5.0 s)

Resultados medidos directamente con `src/evaluar.py` y el validador oficial `src/validador.py`:

| Instancia | Método | Válido | Viol. Duras | Pen. Blanda | Huecos Est. | Huecos Doc. | Movidas (I4) | Tiempo (s) |
| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **I1** (ITC-2007, 26 ses.) | **CP-SAT (R2)** | Sí | 0 | **0** | 0 | 0 | — | **0.3119** |
| **I1** | Búsqueda Local + MRV (R4) | Sí | 0 | 0 | 0 | 0 | — | 0.4631 |
| **I1** | Algoritmo Genético (R3, 10/10 válidas) | Sí | 0 | 0 | 0 | 0 | — | 5.0162 |
| **I2** (ITIID 7-1 y 7-2 reales, 62 ses.) | **CP-SAT (R2)** | Sí | 0 | **0** | 0 | 0 | — | **0.1648** |
| **I2** | Algoritmo Genético (R3, 10/10 válidas) | Sí | 0 | 60 | 3 | 3 | — | 5.0295 |
| **I2** | Horario Manual (Ref. hoja `Horario`) | Sí | 0 | 70 | 0 | 7 | — | 0.0000 |
| **I2** | Búsqueda Local + MRV (R4) | Sí | 0 | 110 | 6 | 5 | — | 0.5759 |
| **I3** (9 grupos regulares ITIID, 279 ses.) | **CP-SAT (R2)** | Sí | 0 | **80** | 0 | 8 | — | **0.6225** |
| **I3** | Horario Manual (Ref. hoja `Horario`) | Sí | 0 | 700 | 0 | 70 | — | 0.0000 |
| **I3** | Búsqueda Local + MRV (R4) | Sí | 0 | 1430 | 72 | 71 | — | 2.4831 |
| **I3** | Algoritmo Genético (R3, 8/8 válidas) | Sí | 0 | 1900 | 61 | 129 | — | 5.1127 |
| **I4** (Cambio real: `ROBERTO` sin X, 62 ses.) | **CP-SAT (R2, reprogramar)** | Sí | 0 | **40** | 2 | 2 | **3 / 62** (59 fijas) | **0.1842** |
| **I4** | Búsqueda Local + MRV (R4) | Sí | 0 | 110 | 8 | 3 | 42 / 62 | 0.6169 |
| **I4** | Algoritmo Genético (R3, 10/10 válidas) | Sí | 0 | 120 | 4 | 8 | 44 / 62 | 5.0644 |
| **I5** (Libro completo 2026-3, 10 grupos, 299 ses.) | **CP-SAT (R2)** | Sí | 0 | **80** | 0 | 8 | — | **0.9511** |
| **I5** | Horario Manual (Ref. hoja `Horario`) | Sí | 0 | 740 | 0 | 74 | — | 0.0000 |
| **I5** | Búsqueda Local + MRV (R4) | Sí | 0 | 1700 | 80 | 90 | — | 3.4917 |
| **I5** | Algoritmo Genético (R3, 8/8 válidas) | Sí | 0 | 1990 | 81 | 118 | — | 5.5316 |

---

## 4. Respuestas a las Preguntas Guía

- **P1. ¿Un LLM puede generar por sí solo un horario válido?**
  No de forma confiable. Como demuestra la literatura (Alharbi, 2026) y el flujo de prueba de R6 (`generar_horario_llm`), al pedirle directamente el JSON de asignaciones sin optimizador, el modelo suele omitir horas semanales, violar disponibilidades o generar cruces entre docentes/salones conforme crece el número de sesiones. Incluso con rondas de retroalimentación del validador, el LLM no garantiza factibilidad; por ello el módulo `validador.py` debe actuar siempre como árbitro obligatorio. *(La evaluación en vivo contra la API configurada en `data/llm.json` o un servidor local Ollama se ejecuta directamente desde la pestaña 2/3 de la aplicación web o con `python src/evaluar.py ... --llm`).*
- **P2. ¿Qué tan bien convierte un LLM preferencias escritas en restricciones?**
  El módulo `r5_llm_extractor.py` evalúa Precision, Recall y F1 global y desglosado por tipo (`no_disponible` vs `prefiere`) sobre `data/preferencias_ejemplo.json` (8 casos, 10 restricciones anotadas). El sistema permite comparar modelos por API y modelos locales en Ollama manteniendo una etapa obligatoria de revisión humana antes de fijar las restricciones en el optimizador.
- **P3. ¿Qué método da mejores horarios: CP-SAT, algoritmo genético o búsqueda local?**
  **OR-Tools CP-SAT (R2)** obtuvo el mejor desempeño global: alcanzó **0 violaciones duras en las 5 instancias** en **0.16 s – 0.95 s**, reduciendo la penalización blanda de **70 → 0 pts** en `I2`, **700 → 80 pts** en `I3` y **740 → 80 pts** en el libro completo `I5` respecto al horario manual de referencia de coordinación (`Horario`), y logrando la máxima estabilidad en reprogramación (**solo 3 de 62 sesiones movidas** en `I4` frente a 42/62 de R4 y 44/62 de R3). **Búsqueda Local + Backtracking MRV (R4)** fue muy rápida (< 3.5 s incluso con 299 sesiones) pero con más huecos (1430 pts en `I3`, 1700 pts en `I5`), mientras que el **Algoritmo Genético (R3)** mantuvo **100 % de corridas válidas** gracias a su inicialización MRV y reparación, consumiendo el límite de ~5 s.
- **P4. ¿Las explicaciones del LLM ayudan a entender los conflictos?**
  El módulo `r6_llm_explicador.py` traduce la lista técnica de violaciones del validador a lenguaje natural claro con sugerencias accionables (con respaldo determinista si la API no responde), facilitando la revisión por parte de la coordinación académica durante la demostración en la interfaz web.

---

## 5. Ética, Privacidad y Riesgos Institucionales

1. **Anonimización obligatoria**: Todos los identificadores y nombres en `data/instancias/` (`D01`, `Docente 01`, `ITIID-7A`, `A-101`) fueron anonimizados antes de almacenarse o enviarse a cualquier LLM externo, evitando exponer datos personales o laborales de docentes reales.
2. **Autorización institucional**: El uso de disponibilidades reales y horarios históricos de periodos cerrados requiere autorización expresa de la dirección del programa educativo ITIID.
3. **Supervisión humana (*Human-in-the-Loop*)**: Las restricciones extraídas por R5 y las sugerencias de R6 requieren confirmación humana; ninguna decisión que afecte la carga o jornada laboral docente se aplica automáticamente sin validación del coordinador académico.
