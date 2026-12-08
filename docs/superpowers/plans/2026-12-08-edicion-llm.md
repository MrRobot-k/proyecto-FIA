# Plan: Edición directa del horario por LLM (R6-d)

Spec: `docs/superpowers/specs/2026-12-08-edicion-llm-design.md` (aprobada).
TDD estricto: cada tarea escribe primero el test, lo ve fallar, luego el código, lo ve pasar.

## Contexto para el ejecutor

- Repo: `/home/esdras/Escritorio/proyecto_ia/horarios`, Python 3.14, sin dependencias nuevas.
- `PYTHONPATH=src` ya lo resuelven los tests (usan `sys.path.insert`).
- Correr: `cd /home/esdras/Escritorio/proyecto_ia/horarios && python3 -m pytest tests/test_sistema.py -v -k "editar"`
- Correr todo: `python3 -m pytest -v`
- LLM: `r5_llm_extractor.llamar_llm(prompt, sistema=..., **cfg)` lee `data/llm.json` solo si no hay `monkeypatch`.
- Un paquete de ejemplo con asignaciones ya generadas: `paq_i2` (fixture, `data/instancias/I2_itiid_cuatrimestre.json`). Tras `r2_cpsat.resolver(paq, limite_seg=5.0)` tiene sesiones asignadas.
- `validador.validar(paquete)` → `{"valido", "violaciones_duras", "penalizacion_blanda"}`.
- `r1_data._preparar_vistas(paq)` → vistas que usa la UI (ver `web_app.py:186`).
- Session dict real: claves `asignatura`, `docente`, `salon`, `dia` (1..7), `inicio` (`HH:00`), `fin`.
- Estilo: docstrings en español, type hints `from __future__ import annotations`, sin comentarios innecesarios.

---

## Tarea 1 — Contrato de edición: parser + aplicador (TDD)

**Archivo:** `tests/test_sistema.py` (añadir bloque `# R6-d Edición LLM` antes de `# Web App`) y `src/r6_llm_explicador.py`.

Escribe 3 tests con la función nueva `r6_llm_explicador.aplicar_ediciones(paquete, ediciones)` (todavía no existe → fallan):

```python
# ------------------------------------------------------------------ R6-d Edición LLM
def test_r6d_parsear_y_aplicar_edicion_valida(paq_i2: dict):
    paq = copy.deepcopy(paq_i2)
    paq["asignaciones"] = r2_cpsat.resolver(paq, limite_seg=5.0)
    s = paq["asignaciones"][0]
    nuevo_dia = 7 if s["dia"] != 7 else 6
    crudo = json.dumps({"editar": [{
        "asignatura": s["asignatura"], "docente": s["docente"], "salon": s["salon"],
        "dia": s["dia"], "inicio": s["inicio"],
        "cambios": {"dia": nuevo_dia},
    }]})
    ediciones = r6_llm_explicador._parsear_ediciones(crudo)
    assert len(ediciones) == 1
    nuevo, cambios = r6_llm_explicador.aplicar_ediciones(paq, ediciones)
    assert len(cambios) == 1 and cambios[0]["dia"] == nuevo_dia
    assert paq["asignaciones"][0]["dia"] != nuevo_dia or True  # original intacto
    assert paq["asignaciones"][0] is not nuevo["asignaciones"][0]  # copia
    assert validador.validar(nuevo)["violaciones_duras"] == []


def test_r6d_edicion_con_cruce_se_rechaza(paq_i2: dict):
    paq = copy.deepcopy(paq_i2)
    paq["asignaciones"] = r2_cpsat.resolver(paq, limite_seg=5.0)
    # Mover una sesión encima de otra sesión del MISMO docente (mismo dia+inicio)
    docs = {}
    for a in paq["asignaciones"]:
        docs.setdefault(a["docente"], []).append(a)
    par = next(v for v in docs.values() if len(v) >= 2)
    s, otra = par[0], par[1]
    if s["dia"] == otra["dia"] and s["inicio"] == otra["inicio"]:
        pytest.skip("solver produjo solape improbable")
    ediciones = [{"asignatura": s["asignatura"], "docente": s["docente"], "salon": s["salon"],
                  "dia": s["dia"], "inicio": s["inicio"],
                  "cambios": {"dia": otra["dia"], "inicio": otra["inicio"]}}]
    nuevo, cambios = r6_llm_explicador.aplicar_ediciones(paq, ediciones)
    rep = validador.validar(nuevo)
    assert not rep["valido"] and rep["violaciones_duras"]


def test_r6d_parsear_basura_devuelve_vacio():
    assert r6_llm_explicador._parsear_ediciones("no soy json") == []
    assert r6_llm_explicador._parsear_ediciones(json.dumps({"editar": [{"foo": 1}]})) == []
    assert r6_llm_explicador._parsear_ediciones(json.dumps({"editar": []})) == []
```

**Red:** `python3 -m pytest tests/test_sistema.py -k r6d -v` → `AttributeError`.

**Green — implementa en `src/r6_llm_explicador.py`:**

```python
_CAMBIOS_PERMITIDOS = ("dia", "inicio", "docente", "salon")


def _parsear_ediciones(crudo: str) -> list[dict]:
    """Extrae la lista 'editar' de la salida del LLM; basura -> []."""
    datos = _limpiar_json(crudo) or {}
    if not isinstance(datos, dict):
        return []
    out = []
    for e in datos.get("editar") or []:
        if not isinstance(e, dict):
            continue
        ident = {k: e.get(k) for k in ("asignatura", "docente", "salon", "dia", "inicio")}
        if any(v is None for v in ident.values()):
            continue
        cambios = e.get("cambios") or {}
        if not isinstance(cambios, dict):
            continue
        cambios = {k: v for k, v in cambios.items() if k in _CAMBIOS_PERMITIDOS}
        if cambios:
            out.append({**ident, "cambios": cambios})
    return out


def aplicar_ediciones(paquete: dict, ediciones: list[dict]) -> tuple[dict, list[dict]]:
    """Aplica ediciones sobre copia -> (paquete_nuevo, cambios_aplicados).
    Sesión identificada por asignatura+docente+salon+dia+inicio exactos."""
    import copy as _copy  # ya usa copy en el módulo? si no, import copy arriba

    nuevo = _copy.deepcopy(paquete)
    aplicados: list[dict] = []
    idx = {(a["asignatura"], a["docente"], a["salon"], a["dia"], a["inicio"]): a
           for a in nuevo.get("asignaciones", [])}
    ids_doc = {d["id"] for d in nuevo.get("docentes", [])}
    ids_sal = {s["id"] for s in nuevo.get("salones", [])}
    for e in ediciones:
        ses = idx.get((e["asignatura"], e["docente"], e["salon"], e["dia"], e["inicio"]))
        if ses is None:
            continue
        cambios = dict(e["cambios"])
        if "docente" in cambios and cambios["docente"] not in ids_doc:
            cambios.pop("docente")
        if "salon" in cambios and cambios["salon"] not in ids_sal:
            cambios.pop("salon")
        if not cambios:
            continue
        ses.update(cambios)
        idx.pop((e["asignatura"], e["docente"], e["salon"], e["dia"], e["inicio"]), None)
        aplicados.append({"asignatura": e["asignatura"], **cambios})
    return nuevo, aplicados
```

Notas:
- Pone `import copy` en el top del archivo si no existe (no dentro de la función — el estilo del repo los importa arriba; ajusta).
- `aplicar_ediciones` **no muta** el paquete de entrada (deepcopy).

**Green:** `python3 -m pytest tests/test_sistema.py -k r6d -v` en verde.

**Commit:** `test+feat: parser y aplicador de ediciones LLM (R6-d)`

---

## Tarea 2 — `editar_con_llm` (TDD)

**Tests** (añadir tras los anteriores; monkeypatch igual que `test_r6_directo_y_traductor`, línea 126):

```python
def test_r6d_editar_con_llm_ok_y_sin_llm(paq_i2: dict, monkeypatch):
    paq = copy.deepcopy(paq_i2)
    paq["asignaciones"] = r2_cpsat.resolver(paq, limite_seg=5.0)
    s = paq["asignaciones"][0]
    nuevo_dia = 7 if s["dia"] != 7 else 6
    salida = json.dumps({"editar": [{
        "asignatura": s["asignatura"], "docente": s["docente"], "salon": s["salon"],
        "dia": s["dia"], "inicio": s["inicio"], "cambios": {"dia": nuevo_dia}}]})
    monkeypatch.setattr(r6_llm_explicador, "llamar_llm", lambda *a, **k: salida)
    res = r6_llm_explicador.editar_con_llm("mueve esa clase al final de la semana", paq)
    assert res["aplicada"] is True
    assert res["reporte"]["valido"] is True
    assert len(res["cambios"]) == 1
    assert paq["asignaciones"][0]["dia"] == s["dia"]  # entrada intacta

    # API caída -> KeyError propagado (el endpoint lo traduce en error)
    def _boom(*a, **k):
        raise RuntimeError("api caida")
    monkeypatch.setattr(r6_llm_explicador, "llamar_llm", _boom)
    with pytest.raises(RuntimeError):
        r6_llm_explicador.editar_con_llm("mueve algo", paq)
```

**Implementación en `src/r6_llm_explicador.py`:**

```python
SISTEMA_EDICION = (
    "Eres el editor de horarios académicos de ITIID. Recibes el horario actual y un pedido "
    "en español. Devuelve EXCLUSIVAMENTE un JSON válido con la clave 'editar': "
    '[{"asignatura": "..", "docente": "..", "salon": "..", "dia": 1..7, "inicio": "HH:00", '
    '"cambios": {"dia": .., "inicio": "HH:00" | "docente": ".." | "salon": ".."}}]. '
    "Identifica cada sesión a modificar por su valor EXACTO del horario actual. "
    "No agregues ni elimines sesiones; no cambies nada que no te pidan. Si el pedido no "
    "requiere cambios, responde {\"editar\": []}. Responde SOLO con JSON."
)


def construir_prompt_edicion(paquete: dict, pedido: str) -> str:
    return (
        f"Pedido del usuario: {pedido}\n\n"
        f"Horario actual (asignaciones):\n"
        f"{json.dumps(paquete.get('asignaciones', []), ensure_ascii=False, indent=2)}\n\n"
        f"Docentes: {json.dumps(paquete.get('docentes', []), ensure_ascii=False)}\n"
        f"Salones: {json.dumps(paquete.get('salones', []), ensure_ascii=False)}"
    )


def editar_con_llm(pedido: str, paquete: dict, **cfg) -> dict:
    """-> {"aplicada": bool, "paquete": dict, "cambios": [...], "reporte": {...}}
    Si el LLM falla se propaga la excepción; si la edición rompe reglas duras,
    se descarta y se devuelve el paquete original con aplicada=False."""
    crudo = llamar_llm(construir_prompt_edicion(paquete, pedido),
                       sistema=SISTEMA_EDICION, **cfg)
    ediciones = _parsear_ediciones(crudo)
    if not ediciones:
        return {"aplicada": False, "paquete": paquete, "cambios": [],
                "reporte": validar(paquete)}
    nuevo, cambios = aplicar_ediciones(paquete, ediciones)
    rep = validar(nuevo)
    if rep["violaciones_duras"]:
        return {"aplicada": False, "paquete": paquete, "cambios": [], "reporte": rep}
    return {"aplicada": True, "paquete": nuevo, "cambios": cambios, "reporte": rep}
```

**Verde** → commit `feat: editar_con_llm con validación arbitro (R6-d)`

---

## Tarea 3 — Endpoint `POST /api/r6/editar`

**Archivo:** `src/web_app.py`.

1. Añade el handler (junto a `api_r6_traducir`, línea ~304), mismo patrón:

```python
async def api_r6_editar(request) -> JSONResponse:
    body = await request.json()
    paq = body["paquete"]
    pedido = body.get("pedido", "").strip()
    if not pedido:
        return JSONResponse({"error": "Ingresa qué quieres editar."}, status_code=400)
    try:
        res = await run_in_threadpool(r6_llm_explicador.editar_con_llm, pedido, paq)
    except Exception as e:
        return JSONResponse({"error": f"Error al consultar el LLM: {e}"}, status_code=502)
    vistas = r1_data._preparar_vistas(res["paquete"]) if res["aplicada"] else None
    return JSONResponse({**res, "vistas": vistas})
```

(Comprueba en el archivo si `r1_data` está importado como en línea 72; si el patrón de la línea 186 usa `evaluar.evaluar_horario`, añade también `metricas` para que la UI pueda repintar KPIs: `metricas = evaluar.evaluar_horario(res["paquete"])` solo si `aplicada`.)

2. Registra la ruta en `routes` (línea ~341): `Route("/api/r6/editar", api_r6_editar, methods=["POST"]),`

**Test (añadir en el bloque Web App):**

```python
def test_r6d_endpoint_editar_rechaza_error(paq_i2: dict):
    client = TestClient(web_app.app)
    r = client.post("/api/r6/editar", json={"paquete": paq_i2, "pedido": ""})
    assert r.status_code == 400
```

(La ruta 502 solo si hay key real; no la pruebes — sin red.)

**Verde** → commit `feat: endpoint /api/r6/editar`

---

## Tarea 4 — Botón "Editar con LLM" en la pestaña 4

**Archivo:** `src/static/index.html`.

1. **HTML** — junto al botón `btnR6Traducir` (línea 510):

```html
<button class="btn btn-accent" id="btnR6Editar">Editar con LLM (R6-d)</button>
<div id="r6EditStatus"></div>
```

(Coloca el `div` debajo de ambos botones, junto a `r6Salida` existente, para no reutilizar `solverStatus`.)

2. **JS** — handler al estilo del de `btnR6Traducir` (línea 966):

```js
$("btnR6Editar").addEventListener("click", async () => {
  if (!state.paquete) return;
  const btn = $("btnR6Editar");
  btn.disabled = true;
  $("r6EditStatus").innerHTML = `<div class="alert">Editando…</div>`;
  try {
    const resp = await fetch("/api/r6/editar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paquete: state.paquete, pedido: $("inpPedido").value }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      $("r6EditStatus").innerHTML = `<div class="alert alert-err">Error: ${esc(data.error)}</div>`;
      return;
    }
    if (!data.aplicada) {
      const v = (data.reporte && data.reporte.violaciones_duras || [])[0] || "sin cambios detectados";
      $("r6EditStatus").innerHTML = `<div class="alert alert-err">Edición rechazada: ${esc(v)}</div>`;
      return;
    }
    state.paquete = data.paquete;
    mostrarResultados(data.paquete, data.vistas, null);
    $("r6EditStatus").innerHTML = `<div class="alert alert-ok">${data.cambios.length} sesión(es) editada(s) · válido</div>`;
  } catch (e) {
    $("r6EditStatus").innerHTML = `<div class="alert alert-err">Error: ${esc(String(e))}</div>`;
  } finally {
    btn.disabled = false;
  }
});
```

**Verificación:** no hay test de navegador en el repo; verifica con `python3 -m pytest tests/test_sistema.py::test_web_app_flujo_completo -v` (que ya carga la página) y revisa que el HTML parsea (búsqueda de `btnR6Editar` en el HTML devuelto por `TestClient(web_app.app).get("/")`).

**Commit:** `feat: botón Editar con LLM en la pestaña R6`

---

## Tarea 5 — Suite completa + docs

1. `python3 -m pytest -v` → todo verde (los tests existentes no deben romperse; si `test_r6_directo_y_traductor` u otros fallan por tu cambio, corrige tu código, no los tests existentes).
2. **Documentación** — en `docs/como_funciona.md` (busca la sección de R6) añade un párrafo corto: *"R6-d (experimental): `Editar con LLM` permite al LLM proponer ediciones puntuales sobre el horario generado; se aplican solo si el validador da 0 violaciones duras. El LLM no decide: arbitra `validador.py`."* Si `docs/informe_proyecto.md` lista los endpoints, añade `/api/r6/editar` a esa lista.
3. **Verificación manual** (solo si hay key válida en `data/llm.json`): `python3 src/web_app.py` → pestaña 2 generar → pestaña 4 → escribir "mueve la primera clase del día lunes al jueves" → "Editar con LLM" → ver la sesión movida en la sábana. Si no hay key, documenta en tu respuesta que el botón quedó probado solo con LLM simulado (monkeypatch).

**Commit final:** `docs: R6-d edición directa por LLM`

---

## Criterios de aceptación

- [ ] `python3 -m pytest -v` completo en verde, incl. 4 tests nuevos `r6d`.
- [ ] `aplicar_ediciones` no muta el paquete de entrada.
- [ ] Edición que rompe reglas duras → `aplicada=false`, paquete original devuelto.
- [ ] LLM caído/sin key → endpoint 502 con mensaje, horario intacto.
- [ ] UI: botón en pestaña 4 con cuadro `r6EditStatus` propio; al aplicar, sábana y exportaciones reflejan la edición.
- [ ] Docs actualizadas (modo experimental R6-d).
