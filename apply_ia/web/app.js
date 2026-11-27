"use strict";

const byId = (id) => document.getElementById(id);
const picker = byId("archivo");
const dropzone = byId("elegir-archivo");
const analyze = byId("analizar");
const example = byId("ejemplo");
const column = byId("columna");
const results = byId("resultados");
const editor = byId("editor");
const search = byId("buscar");
const topicFilter = byId("filtro-tema");
const sentimentFilter = byId("filtro-sentimiento");
const stateFilter = byId("filtro-estado");
const sentimentNames = { negativo: "Negativo", intermedio: "Intermedio", positivo: "Positivo" };
const stateNames = { pendiente: "Pendiente", validada: "Validada", excluir: "Excluida", prioridad: "Por verificar" };
const number = new Intl.NumberFormat("es-CO");
const alphabetical = new Intl.Collator("es");
const pageSize = 10;
const maxFileSize = 5 * 1024 * 1024;
const maxReviewSize = 16 * 1024 * 1024;

let file = null;
let inspection = null;
let busy = false;
let dataset = null;
let page = 0;
let editing = null;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function option(value, text) {
  return new Option(text, value);
}

function message(id, text) {
  const node = byId(id);
  node.textContent = text;
  if (node.getAttribute("role") === "alert") node.hidden = !text;
}

async function request(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Se perdió la conexión con el panel local. Comprueba que siga abierto.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.error || "No se pudo completar la operación.");
  }
  return response;
}

function setBusy(value) {
  busy = value;
  dropzone.disabled = value;
  example.disabled = value;
  column.disabled = value;
  analyze.disabled = value || !file || !inspection || (!inspection.reviewed && !column.value);
}

async function inspectFile(selected) {
  file = null;
  inspection = null;
  byId("campo-columna").hidden = true;
  byId("nombre-archivo").textContent = selected.name;
  byId("formatos").textContent = "UTF-8 · Máximo 5 MB";
  analyze.textContent = "Analizar reseñas";
  message("error-archivo", "");
  message("estado-archivo", "Leyendo encabezados del CSV…");

  if (!selected.name.toLowerCase().endsWith(".csv")) {
    throw new Error("Selecciona un archivo con extensión .csv.");
  }
  if (selected.size > maxReviewSize) throw new Error("El CSV supera el máximo de 16 MB para revisiones.");
  const response = await request("/api/columnas", { method: "POST", body: selected });
  inspection = await response.json();
  if (!inspection.reviewed && selected.size > maxFileSize) {
    throw new Error("El CSV para analizar supera el máximo de 5 MB.");
  }
  file = selected;
  const labels = inspection.columns.filter((name) => name);
  column.replaceChildren(
    option("", "Selecciona una columna"),
    ...labels.map((label) => option(label, label)),
  );
  column.value = inspection.default || (labels.length === 1 ? labels[0] : "");
  byId("campo-columna").hidden = inspection.reviewed;
  analyze.textContent = inspection.reviewed ? "Abrir revisiones" : "Analizar reseñas";
  message("estado-archivo", inspection.reviewed ? "Archivo de revisiones detectado." : "");
}

async function selectFile(selected) {
  if (!selected || busy) return;
  setBusy(true);
  try {
    await inspectFile(selected);
  } catch (error) {
    message("estado-archivo", "");
    message("error-archivo", error.message);
  } finally {
    setBusy(false);
  }
}

async function runAnalysis() {
  if (!file || !inspection) return;
  message("error-archivo", "");
  message("estado-archivo", inspection.reviewed
    ? "Abriendo revisiones…"
    : "Analizando reseñas… La primera vez se descarga el modelo.");
  const path = inspection.reviewed
    ? "/api/reabrir"
    : "/api/analizar?" + new URLSearchParams({ columna: column.value });
  const response = await request(path, { method: "POST", body: file });
  dataset = await response.json();
  dataset.name = file.name;
  resetFilters();
  render();
  message("estado-archivo", "");
  message("error-resultados", "");
  message("estado-resultados", "");
  results.hidden = false;
  byId("titulo-resultados").focus({ preventScroll: true });
  results.scrollIntoView({ block: "start" });
}

function resetFilters() {
  search.value = "";
  sentimentFilter.value = "";
  stateFilter.value = "";
  topicFilter.replaceChildren(
    option("", "Todos los temas"),
    ...dataset.topics.map((topic) => option(topic, topic)),
  );
  page = 0;
}

function countLabels(items, field) {
  const totals = new Map();
  items.forEach((item) => {
    const values = Array.isArray(item[field]) ? item[field] : [item[field]];
    values.forEach((name) => totals.set(name, (totals.get(name) || 0) + 1));
  });
  return totals;
}

function metric(label, value) {
  const group = element("dl", "panel metric");
  group.append(element("dt", "", label), element("dd", "", number.format(value)));
  return group;
}

function render() {
  const active = dataset.items.filter((item) => item.state !== "excluir");
  const states = countLabels(dataset.items, "state");
  const sentiments = countLabels(active, "sentiment");
  const source = [dataset.name];
  if (dataset.duplicates) source.push(`${number.format(dataset.duplicates)} por duplicado`);
  if (dataset.blanks) source.push(`${number.format(dataset.blanks)} sin texto`);
  if (states.get("excluir")) source.push(`Excluidas ${number.format(states.get("excluir"))}`);
  byId("origen-resultados").textContent = source.join(" · ");
  byId("metricas").replaceChildren(
    metric("Reseñas incluidas", active.length),
    metric("Negativas", sentiments.get("negativo") || 0),
    metric("Pendientes", states.get("pendiente") || 0),
    metric("Validadas", states.get("validada") || 0),
  );
  renderSentiments(sentiments, active.length);
  renderTopics(countLabels(active, "topics"));
  renderTable();
}

function renderSentiments(totals, total) {
  const chart = byId("grafico-sentimientos");
  const distribution = element("div", "distribution");
  distribution.setAttribute("aria-hidden", "true");
  const legend = element("ul", "legend");
  for (const [key, label] of Object.entries(sentimentNames)) {
    const count = totals.get(key) || 0;
    if (count) {
      const segment = element("span", `segment ${key}`);
      segment.style.flex = `${count} 1 0`;
      distribution.append(segment);
    }
    const item = element("li");
    const swatch = element("span", `swatch ${key}`);
    swatch.setAttribute("aria-hidden", "true");
    const percent = total ? Math.round(100 * count / total) : 0;
    item.append(swatch, element("span", "", label), element("strong", "legend-value", `${number.format(count)} · ${percent} %`));
    legend.append(item);
  }
  chart.replaceChildren(distribution, legend);
}

function renderTopics(totals) {
  const chart = byId("grafico-temas");
  const topics = [...totals].sort((a, b) => b[1] - a[1] || alphabetical.compare(a[0], b[0]));
  if (!topics.length) {
    chart.replaceChildren(element("p", "empty-chart", "Las reseñas incluidas aparecerán aquí."));
    return;
  }
  const rows = element("ul", "topic-bars");
  for (const [name, count] of topics) {
    const bar = element("progress");
    bar.max = topics[0][1];
    bar.value = count;
    bar.setAttribute("aria-hidden", "true");
    const row = element("li");
    row.append(element("span", "", name), bar, element("strong", "", number.format(count)));
    rows.append(row);
  }
  chart.replaceChildren(rows);
}

function searchable(text) {
  return text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLocaleLowerCase("es");
}

function matchesFilters(item, query) {
  const tagged = item.state === "pendiente" && item.reason;
  const matchesState = !stateFilter.value || (stateFilter.value === "prioridad" ? tagged : item.state === stateFilter.value);
  return matchesState && (!topicFilter.value || item.topics.includes(topicFilter.value))
    && (!sentimentFilter.value || item.sentiment === sentimentFilter.value)
    && (!query || searchable(`${item.review.id} ${item.review.text}`).includes(query));
}

function reviewRow(item) {
  const row = element("tr");
  const review = element("td");
  review.append(element("span", "review-id", item.review.id), element("p", "review-text", item.review.text));
  const topics = element("td", "", item.topics.join(", ") || "—");
  const sentiment = element("td");
  const sentimentLabel = sentimentNames[item.sentiment] || "—";
  sentiment.append(element("span", `tag ${sentimentNames[item.sentiment] ? item.sentiment : ""}`, sentimentLabel));
  const state = element("td");
  const status = item.state === "pendiente" && item.reason ? "prioridad" : item.state;
  state.append(element("span", `tag ${status}`, stateNames[status]));
  const action = element("td");
  const button = element("button", "button secondary", "Revisar");
  button.type = "button";
  button.id = `revisar-${item.review.id}`;
  button.setAttribute("aria-label", `Revisar reseña ${item.review.id}`);
  button.addEventListener("click", () => openEditor(item));
  action.append(button);
  row.append(review, topics, sentiment, state, action);
  return row;
}

function renderTable() {
  const query = searchable(search.value.trim());
  const matches = dataset.items.filter((item) => matchesFilters(item, query));
  const lastPage = Math.max(0, Math.ceil(matches.length / pageSize) - 1);
  page = Math.min(page, lastPage);
  const from = page * pageSize;
  const visible = matches.slice(from, from + pageSize);
  byId("filas").replaceChildren(...visible.map(reviewRow));
  byId("sin-resultados").hidden = Boolean(matches.length);
  byId("tabla").hidden = !matches.length;
  const range = visible.length > 1
    ? `${number.format(from + 1)}–${number.format(from + visible.length)}`
    : number.format(from + 1);
  byId("conteo-tabla").textContent = matches.length > 1
    ? `${range} de ${number.format(matches.length)} reseñas`
    : `${matches.length} ${matches.length === 1 ? "reseña" : "reseñas"}`;
  byId("anterior").disabled = page === 0;
  byId("siguiente").disabled = page === lastPage;
}

function openEditor(item) {
  editing = item;
  byId("titulo-editor").textContent = `Revisar ${item.review.id}`;
  byId("texto-editor").textContent = item.review.text;
  const model = sentimentNames[item.model_sentiment];
  byId("prediccion-editor").textContent = model
    ? `Predicción original · ${model}${item.score ? ` · ${item.score}` : ""}`
    : "Predicción original sin registrar";
  const reason = byId("motivo-editor");
  reason.textContent = item.reason;
  reason.hidden = !item.reason;
  byId("sentimiento-editor").value = sentimentNames[item.sentiment] ? item.sentiment : "intermedio";
  byId("estado-editor").value = item.state === "excluir" ? "excluir" : "validada";
  const topics = dataset.topics.filter((topic) => topic !== "Sin tema").map((topic) => {
    const label = element("label");
    const input = element("input");
    input.type = "checkbox";
    input.value = topic;
    input.checked = item.topics.includes(topic);
    label.append(input, document.createTextNode(topic));
    return label;
  });
  byId("opciones-tema").replaceChildren(...topics);
  editor.showModal();
}

async function download(kind, filename, button) {
  message("error-resultados", "");
  button.disabled = true;
  try {
    const response = await request(`/api/exportar/${kind}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(dataset.items),
    });
    const url = URL.createObjectURL(await response.blob());
    const link = element("a");
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    message("estado-resultados", `Descarga preparada · ${filename}`);
  } catch (error) {
    message("error-resultados", error.message);
  } finally {
    button.disabled = false;
  }
}

dropzone.addEventListener("click", () => picker.click());
picker.addEventListener("change", () => {
  selectFile(picker.files[0]);
  picker.value = "";
});
dropzone.addEventListener("dragover", (event) => {
  event.preventDefault();
  if (!busy) dropzone.classList.add("dragging");
});
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragging"));
dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropzone.classList.remove("dragging");
  selectFile(event.dataTransfer.files[0]);
});
column.addEventListener("change", () => setBusy(false));
analyze.addEventListener("click", async () => {
  setBusy(true);
  try {
    await runAnalysis();
  } catch (error) {
    message("estado-archivo", "");
    message("error-archivo", error.message);
  } finally {
    setBusy(false);
  }
});
example.addEventListener("click", async () => {
  setBusy(true);
  message("error-archivo", "");
  message("estado-archivo", "Cargando archivo de ejemplo…");
  try {
    const response = await request("/api/ejemplo");
    const blob = await response.blob();
    await inspectFile(new File([blob], "resenas-ejemplo.csv", { type: "text/csv" }));
    await runAnalysis();
  } catch (error) {
    message("estado-archivo", "");
    message("error-archivo", error.message);
  } finally {
    setBusy(false);
  }
});

for (const control of [search, topicFilter, sentimentFilter, stateFilter]) {
  control.addEventListener(control === search ? "input" : "change", () => {
    page = 0;
    renderTable();
  });
}
byId("anterior").addEventListener("click", () => {
  page -= 1;
  renderTable();
});
byId("siguiente").addEventListener("click", () => {
  page += 1;
  renderTable();
});
byId("cerrar-editor").addEventListener("click", () => editor.close());
byId("form-revision").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!editing) return;
  const topics = [...byId("opciones-tema").querySelectorAll("input:checked")].map((input) => input.value);
  editing.topics = topics.length ? topics : ["Sin tema"];
  editing.sentiment = byId("sentimiento-editor").value;
  editing.state = byId("estado-editor").value;
  const reviewId = editing.review.id;
  editor.close();
  render();
  message("estado-resultados", `Revisión guardada · ${reviewId}. Descarga el CSV para conservarla.`);
  (byId(`revisar-${reviewId}`) || search).focus();
});
editor.addEventListener("close", () => { editing = null; });
byId("exportar-csv").addEventListener("click", (event) => download("csv", "resenas-revisadas.csv", event.currentTarget));
byId("exportar-informe").addEventListener("click", (event) => download("informe", "informe.md", event.currentTarget));
