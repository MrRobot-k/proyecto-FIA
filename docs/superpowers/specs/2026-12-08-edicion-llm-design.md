# Edición directa del horario por LLM (R6-d) · Diseño

Fecha: 2026-12-08 · Estado: aprobado por el usuario (enfoque A)

## 1. Objetivo

Permitir que el LLM **edite** el horario ya generado a partir de un pedido en español
("mueve Física del martes al jueves"), aplicando solo los cambios pedidos, sin regenerar
todo el horario y sin que el solver intervenga.

Hoy solo existen: R5 (texto → restricciones, sin tocar el horario) y R6
("Traducir y Reprogramar" → CP-SAT decide). Este módulo añade un tercer camino.

## 2. Regla del proyecto que esto toca (decisión explícita)

El README y `docs/` afirman que *"el LLM nunca asigna clases"*. Aquí el LLM **propone la
edición y `validador.py` la acepta o la rechaza**: no decide, solo sugiere. Se documenta en
`docs/como_funciona.md` como modo experimental (R6-d) para no contradecir la regla central
sin avisar.

## 3. Alcance

**Sí:**
- Mover o reasignar sesiones existentes (`dia`, `inicio`, `docente`, `salon`).
- Aplicar la edición solo si `validar()` devuelve **0 violaciones duras**.
- Si el LLM falla o la API está caída: mensaje de error y horario intacto.

**No (YAGNI):**
- Agregar o quitar sesiones: `validador.py:77-83` exige que `horas_semanales` cuadre, así
  que esas ediciones siempre serían rechazadas.
- Regenerar el horario completo (eso ya es `llm_directo`).
- Editor manual de celdas en la UI.
- Reintento con rondas de corrección (solo 1 intento; si falla, no se aplica).

## 4. Contrato de edición

Entrada (texto libre en español) → salida del LLM, JSON:

```json
{"editar": [
  {"asignatura": "ITIID-1-1-09", "docente": "MASCORRO", "salon": "A-ITIID-1-1",
   "dia": 1, "inicio": "07:00",
   "cambios": {"dia": 4, "inicio": "10:00"}}
]}
```

- La sesión se identifica por la tupla `asignatura + docente + salon + dia + inicio`
  (coincidencia exacta sobre `paquete["asignaciones"]`).
- `cambios` solo puede contener `dia` (1–7), `inicio` (`HH:00`), `docente` o `salon`
  (ids que existan en el paquete). Cualquier otra clave se descarta.
- Lista vacía o JSON ilegible → error, sin edición.

## 5. Backend

**`src/r6_llm_explicador.py`**
- `construir_prompt_edicion(paquete, pedido) -> str`: datos del problema + horario actual
  (las 299 sesiones serializadas) + el pedido.
- `editar_con_llm(pedido, paquete, **cfg) -> dict`:
  1. `llamar_llm(...)` → parseo (`_limpiar_json` + filtro de campos, mismo estilo que
     `_parsear_asignaciones_llm`).
  2. Aplica los cambios sobre `copy.deepcopy(paquete)`.
  3. `validar(copia)` → si `violaciones_duras` no está vacío, **descarta** la copia.
  4. Devuelve `{"paquete": …, "cambios": [...], "reporte": {...}, "aplicada": bool}`.
  5. Excepción de red/API → se propaga; el endpoint la traduce en error 400/502.
     Nunca se muta el `paquete` de entrada.

**`src/web_app.py`**
- `POST /api/r6/editar` con `{paquete, pedido}` → mismo patrón que `api_r6_traducir`
  (`run_in_threadpool`, `JSONResponse` con `{"error": …}` en 400 si falla).
- Registrado en la lista `routes`.

## 6. Frontend (`src/static/index.html`)

- Botón **"Editar con LLM"** bajo "Traducir y Reprogramar" en la pestaña 4, con su propio
  cuadro de estado (`r6EditStatus`), **independiente de `solverStatus`** (ese vive en la
  pestaña 2 y causó que el error quedara invisible la otra vez).
- Estados: *"Editando…"* → *"N sesiones editadas · válido"* (actualiza `state.paquete` y
  repinta las vistas) o *"Edición rechazada: <violación>"* o *"Error: <msg>"*.
- El paquete devuelto se guarda en `state.paquete` solo cuando `aplicada` es `true`, para
  que la exportación Excel/PDF salga con la edición.

## 7. Tests (`tests/test_sistema.py`)

1. Parser de la salida del LLM: campos válidos se conservan, basura se descarta.
2. Aplicador: edición que respeta disponibilidad y cruces → `aplicada=true`, `valido=true`,
   y solo cambian las sesiones indicadas (comparar lista antes/después).
3. Edición que produce un cruce (dos clases del mismo docente a la misma hora) →
   `aplicada=false` y el paquete devuelto es idéntico al original.
4. Sin red: la función se prueba inyectando la salida del LLM (separar parseo/aplicación
   de la llamada), de modo que `pytest` pase sin API key.

## 8. Verificación

- `python3 -m pytest -v` en verde.
- Prueba manual con la app: generar horario en la pestaña 2 → pestaña 4 → editar → ver la
  sesión movida en la sábana (si hay key válida en `data/llm.json`).

## 9. Riesgos

- Sin API key válida el botón solo puede mostrar error (limitación aceptada por el usuario).
- Un pedido ambiguo puede hacer que el LLM edite otra sesión de la misma asignatura; el
  contrato de identificación exacta mitiga eso, no lo elimina.
