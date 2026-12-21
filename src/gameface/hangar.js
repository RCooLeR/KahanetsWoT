// Only this module owns the hangar overlay. All writes go through the Python model.
// The build includes the locale catalog before this module.
const placements = ["underBattle", "scheduleCard", "statusBar"];
const languages = Object.keys(copy).sort((a, b) => copy[a].label.localeCompare(copy[b].label));
const languagesPerPage = 12;
const warheliosLanguages = ["ja", "ko", "th", "vi", "zh_cn", "zh_tw"];
const root = document.createElement("div");
root.id = "kahanets-wot";
let model, widget, modal, drag, localPosition;
let state = {}, providers = [], config, words;
let previousJson = "", previousIndex = "";
let screen = "", region = "", provider = null, queue = null, page = 0;
let justSaved = false;
let renderAfterDrag = false;

function node(parent, className, text) {
  const element = document.createElement("div");
  element.className = "kw-" + className;
  if (text !== undefined) element.textContent = text;
  parent.appendChild(element);
  return element;
}

function button(parent, label, run, variant = "") {
  const element = node(parent, "button " + variant, label);
  element.setAttribute("role", "button");
  element.addEventListener("click", event => {
    event.stopPropagation();
    if (run) run();
  });
  if (!run) element.classList.add("kw-disabled");
  return element;
}

function send(action, data = {}) {
  try {
    model.onAction(Object.assign({ action }, data));
  } catch (error) {
    state.error = "error";
    if (screen) displayPanel();
  }
}

function setTextLanguage(element, code) {
  element.setAttribute("lang", code.replace("_", "-"));
  // Match the two font families used in the native hangar, even on a manual override.
  if (warheliosLanguages.includes(code)) element.classList.add("kw-warhelios");
  else element.classList.remove("kw-warhelios");
}

function title(item) {
  return item[state.language] || item[state.language.split("_")[0]] || item.en || item.uk;
}

function duration(minutes) {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  const parts = [];
  if (h) parts.push(h + " " + words.hour);
  if (m || !h) parts.push(m + " " + words.min);
  return parts.join(" ");
}

function lamp(parent) {
  const mark = node(parent, "lamp");
  node(mark, "flame");
  node(mark, "bowl");
}

function failure(reason) {
  if (/^http\d{3}$/.test(reason)) return words.http + " " + reason.slice(4);
  return words[reason] || words.offline;
}

function summary(parent, compact) {
  const view = state.view;
  if (!config.selected) {
    node(parent, "strong", words.choose);
    return;
  }
  if (!view) {
    node(parent, "label", state.problem ? failure(state.problem) : words.loading);
    return;
  }
  const off = view.state === "offSoon";
  const next = off || view.state === "onSoon";
  if (next) {
    const short = off ? words.offShort : words.onShort;
    node(parent, "label", compact ? short : words[view.state]);
    node(parent, "strong", duration(view.minutes));
    const day = view.tomorrow ? words.tomorrow + " " : "";
    node(parent, "time", day + view.time);
  } else {
    const unknownEnd = view.state === "unknown" && view.start;
    node(parent, "label", unknownEnd ? words.unconfirmed : words[view.state]);
    if (view.state === "possible") {
      const day = view.tomorrow ? words.tomorrow + " " : "";
      node(parent, "time", day + view.start + "–" + view.end);
    }
  }
}

function minute(clock) {
  const parts = clock.split(":");
  return Number(parts[0]) * 60 + Number(parts[1]);
}

function timeline(parent, view) {
  const bar = node(parent, "track");
  for (const item of view.today) {
    const segment = node(bar, item.kind === "possible" ? "possible" : "outage");
    segment.style.left = minute(item.from) / 14.4 + "%";
    segment.style.width = (minute(item.to) - minute(item.from)) / 14.4 + "%";
  }
  node(bar, "now").style.left = minute(view.now) / 14.4 + "%";
  const ticks = node(parent, "row kw-between kw-muted");
  for (const clock of ["00", "06", "12", "18", "24"]) node(ticks, "tick", clock);
}

function drawWidget() {
  if (widget) widget.remove();
  const placement = config.placement;
  const card = placement === "scheduleCard";
  const view = state.view;
  widget = node(root, "widget kw-" + placement);
  widget.setAttribute("role", "button");
  if (view && view.state === "onSoon") widget.classList.add("kw-green");
  if (view && (view.state === "emergency" || (view.minutes <= 5 && view.state === "offSoon"))) {
    widget.classList.add("kw-urgent");
  }
  const heading = node(widget, "row");
  lamp(heading);
  if (card) {
    const suffix = config.selected ? "  ·  " + config.selected.label : "";
    node(heading, "label kw-grow", words.name + suffix);
  } else {
    summary(heading, placement === "statusBar");
  }
  if ((state.problem && view) || state.error === "write") node(heading, "warning", "!");
  const grip = node(heading, "grip");
  for (let i = 0; i < 3; i++) node(grip, "gripBar");
  if (card) {
    summary(node(widget, "row kw-cardSummary"), false);
    if (view && view.state !== "unknown") timeline(widget, view);
  }
  widget.addEventListener("mousedown", beginDrag);
  widget.addEventListener("click", () => {
    if (!suppressClick) openPanel();
    suppressClick = false;
  });
  positionWidget();
}

function clamp(n, low, high) {
  return Math.max(low, Math.min(high, n));
}

// Store fractions of the available travel, not screen coordinates. The timer
// stays inside the window even as its translated text and UI scale change.
function bounds() {
  const area = root.getBoundingClientRect();
  const size = widget.getBoundingClientRect();
  const pageNode = document.querySelector('[class*="HangarScreen_hangarPage_"]');
  const hangar = pageNode && pageNode.getBoundingClientRect();
  const top = hangar && hangar.top > 0 ? hangar.top - area.top : area.height * 0.11;
  // The separate footer view owns input below the hangar, even over visible content.
  // The carousel's top follows the current row count and the client's UI scale.
  let bottom = hangar && hangar.height > 0 ? Math.min(area.bottom, hangar.bottom) : area.bottom;
  const carousel = document.querySelector('[class*="Page_carousel_"]');
  if (carousel) {
    const rect = carousel.getBoundingClientRect();
    if (rect.height > 0 && rect.top > area.top + top) bottom = Math.min(bottom, rect.top);
  }
  const left = 6;
  const limit = Math.max(0, bottom - area.top - size.height - 6);
  const y = clamp(top + 4, 0, limit);
  return {
    left, top: y, width: Math.max(0, area.width - size.width - left * 2),
    height: limit - y, area
  };
}

function preset(b) {
  if (config.placement === "statusBar") return [b.width / 2, b.height];
  if (config.placement === "scheduleCard") {
    const missions = document.querySelector('[class*="HangarScreen_userMissions_"]');
    const box = missions && missions.getBoundingClientRect();
    const space = box && box.width ? box.width + 18 : 18;
    return [b.width - space, 14];
  }
  let bottom = b.top;
  for (const key of ["vehicleInfo", "centeredHeader"]) {
    const header = document.querySelector('[class*="HangarScreen_' + key + '_"]');
    if (header) {
      const rect = header.getBoundingClientRect();
      if (rect.height > 0 && rect.bottom < b.area.height * 0.46) {
        bottom = Math.max(bottom, rect.bottom - b.area.top);
      }
    }
  }
  return [b.width / 2, bottom - b.top + 8];
}

function move(b, x, y) {
  const dx = clamp(x, 0, b.width);
  const dy = clamp(y, 0, b.height);
  widget.style.left = Math.round(b.left + dx) + "px";
  widget.style.top = Math.round(b.top + dy) + "px";
  return [Math.round(dx * 10000 / (b.width || 1)), Math.round(dy * 10000 / (b.height || 1))];
}

function positionWidget() {
  if (!widget || drag || !root.parentNode) return;
  const b = bounds();
  const p = localPosition || config.positions[config.placement];
  const xy = p ? [p[0] * b.width / 10000, p[1] * b.height / 10000] : preset(b);
  move(b, xy[0], xy[1]);
}

let suppressClick = false;

function beginDrag(event) {
  if (event.button !== 0 || drag || screen) return;
  event.stopPropagation();
  const b = bounds();
  const rect = widget.getBoundingClientRect();
  suppressClick = false;
  drag = { b, startX: event.clientX, startY: event.clientY,
    x: rect.left - b.area.left - b.left, y: rect.top - b.area.top - b.top };
  document.addEventListener("mousemove", dragMove, true);
  document.addEventListener("mouseup", finishDrag, true);
  window.addEventListener("blur", cancelDrag);
}

function dragMove(event) {
  if (!drag) return;
  const dx = event.clientX - drag.startX;
  const dy = event.clientY - drag.startY;
  if (!drag.point && dx * dx + dy * dy < 25) return;
  event.stopPropagation();
  event.preventDefault();
  widget.classList.add("kw-moving");
  drag.point = move(drag.b, drag.x + dx, drag.y + dy);
  suppressClick = true;
}

function finishDrag(event) {
  if (!drag || (event && event.button !== 0)) return;
  const point = drag.point;
  document.removeEventListener("mousemove", dragMove, true);
  document.removeEventListener("mouseup", finishDrag, true);
  window.removeEventListener("blur", cancelDrag);
  drag = null;
  widget.classList.remove("kw-moving");
  if (point && event) {
    event.stopPropagation();
    localPosition = point;
    send("move", { value: config.placement, x: point[0], y: point[1] });
  }
  if (renderAfterDrag) sync();
  renderAfterDrag = false;
  positionWidget();
}

function cancelDrag() {
  finishDrag(null);
}

function openPanel() {
  justSaved = false;
  if (!config.selected) startWizard();
  else show("details");
}

function startWizard() {
  region = "";
  provider = null;
  queue = null;
  send("index", { value: "reload" });
  show("region");
}

function show(next) {
  screen = next;
  page = 0;
  if (next === "language") page = Math.floor(languages.indexOf(state.language) / languagesPerPage);
  displayPanel();
}

function closePanel() {
  if (state.saving || ["region", "provider", "pick"].includes(screen)) send("cancel");
  show("");
}

function actionRow(box) {
  return node(box, "row kw-between kw-actions");
}

function pageList(box, list, count, draw) {
  const last = Math.max(0, Math.ceil(list.length / count) - 1);
  page = clamp(page, 0, last);
  const start = page * count;
  draw(list.slice(start, start + count));
  if (!last) return;
  const nav = node(box, "row kw-between kw-pages");
  const turn = n => () => { page = n; displayPanel(); };
  button(nav, "‹", page > 0 ? turn(page - 1) : null);
  node(nav, "muted", (page + 1) + " / " + (last + 1));
  button(nav, "›", page < last ? turn(page + 1) : null);
}

function chooseProvider(item) {
  provider = item;
  const saved = config.selected;
  queue = saved && saved.supplier === provider.id
    ? provider.queues.find(q => q.id === saved.queue) : null;
  show("pick");
}

function wizard(box) {
  node(box, "title", words[screen]);
  if (state.loading || !providers.length) {
    if (state.loading) node(box, "note", words.loading);
    const actions = actionRow(box);
    button(actions, words.cancel, closePanel);
    button(actions, words.setup, () => show("settings"));
    if (!state.loading) button(actions, words.reload, startWizard, "kw-primary");
    return;
  }
  const group = providers.filter(item => item.region.uk === region);
  if (screen === "pick") {
    node(box, "note", title(provider.region) + "  ·  " + title(provider.name));
    pageList(box, provider.queues, 18, entries => {
      let line;
      entries.forEach((item, index) => {
        if (index % 6 === 0) line = node(box, "row kw-choices");
        const active = queue && queue.id === item.id;
        button(line, (active ? "✓ " : "") + item.name, state.saving ? null : () => {
          queue = item;
          displayPanel();
        }, "kw-choice" + (active ? " kw-active" : ""));
      });
    });
    const actions = actionRow(box);
    button(actions, state.saving ? words.cancel : words.back, () => {
      if (state.saving) closePanel();
      else show(group.length > 1 ? "provider" : "region");
    });
    const save = () => {
      previousJson = "";
      state.saving = true;
      state.error = "";
      displayPanel();
      send("select", { supplier: provider.id, queue: queue.id });
    };
    const label = state.saving ? words.saving : words.save + (queue ? "  " + queue.name : "");
    button(actions, label, queue && !state.saving ? save : null, "kw-primary");
    return;
  }
  if (screen === "region") {
    const areas = [];
    for (const item of providers) {
      if (!areas.some(area => area.uk === item.region.uk)) areas.push(item.region);
    }
    areas.sort((a, b) => title(a).localeCompare(title(b)));
    pageList(box, areas, 6, visible => {
      for (const area of visible) {
        button(box, title(area) + "    ›", () => {
          region = area.uk;
          const choices = providers.filter(p => p.region.uk === region);
          if (choices.length === 1) chooseProvider(choices[0]);
          else show("provider");
        }, "kw-list");
      }
    });
  } else {
    if (group.length) node(box, "note", title(group[0].region));
    pageList(box, group, 5, visible => {
      for (const item of visible) {
        button(box, title(item.name) + "    ›", () => chooseProvider(item), "kw-list");
      }
    });
  }
  const actions = actionRow(box);
  if (screen === "provider") button(actions, words.back, () => show("region"));
  else button(actions, words.cancel, closePanel);
  button(actions, words.setup, () => show("settings"));
}

function toggle(parent, label, active, run, style) {
  const control = button(parent, (active ? "✓   " : "—   ") + label, run,
    style + (active ? " kw-active" : ""));
  control.setAttribute("aria-pressed", String(active));
}

function settingsPanel(box) {
  node(box, "title", words.setup);
  node(box, "note", words.placement);
  const line = node(box, "row kw-choices");
  for (const value of placements) {
    button(line, words[value], () => send("placement", { value }),
      "kw-grow" + (config.placement === value ? " kw-active" : ""));
  }
  const reset = node(box, "row kw-between kw-section");
  node(reset, "muted", words.drag);
  button(reset, words.reset, () => {
    localPosition = null;
    send("reset", { value: config.placement });
  });
  for (const key of ["hangar", "battle"]) {
    toggle(box, words[key], config[key], () => send(key), "kw-list");
  }
  node(box, "note", words.reminder);
  const times = node(box, "row kw-choices kw-leads");
  for (const value of state.offeredLeads) {
    toggle(times, duration(value), config.leadMinutes.includes(value),
      () => send("leadMinutes", { value }), "kw-grow");
  }
  node(box, "note", words.changes);
  node(box, "muted", words.privacy);
  const actions = actionRow(box);
  button(actions, words.back, openPanel);
  button(actions, words.language + "  ·  " + words.label + "   ›", () => show("language"), "kw-language");
}

function languagePanel(box) {
  node(box, "title", words.language);
  function option(parent, code, label) {
    const active = config.language === code;
    const control = button(parent, label, () => {
      send("language", { value: code });
      show("settings");
    }, "kw-language" + (active ? " kw-active" : ""));
    control.setAttribute("aria-pressed", String(active));
    if (code !== "auto") setTextLanguage(control, code);
  }
  option(box, "auto", words.automatic + "  ·  " + copy[state.clientLanguage].label);
  pageList(box, languages, languagesPerPage, codes => {
    let line;
    codes.forEach((code, index) => {
      if (index % 2 === 0) line = node(box, "row kw-choices kw-languages");
      option(line, code, copy[code].label);
    });
  });
  button(actionRow(box), words.back, () => show("settings"));
}

function details(box) {
  const item = config.selected;
  const view = state.view;
  if (justSaved) node(box, "success", "✓  " + words.saved);
  node(box, "title", words.queue + "  " + item.label);
  node(box, "note", title(item.region) + "  ·  " + title(item.provider));
  summary(node(box, "row kw-detail"), false);
  if (view) {
    const caption = node(box, "row kw-between kw-section");
    node(caption, "muted", words.planned);
    node(caption, "muted", view.now + "  ·  " + words.kyiv);
    if (view.today.length) {
      timeline(box, view);
      const entries = view.today.map(o => (o.kind === "possible" ? "? " : "") + o.from + "–" + o.to);
      pageList(box, entries, 6, visible => node(box, "note", visible.join("    ")));
    } else if (view.state === "none" || view.state === "offSoon") {
      node(box, "note", words.absent);
    }
    if (view.state === "possible" || view.state === "emergency") node(box, "warning", words.pending);
    if (state.problem) node(box, "warning", failure(state.problem));
  }
  if (item.credit) node(box, "note", title(item.credit));
  const row = actionRow(box);
  button(row, words.change, startWizard);
  if (item.feedback) button(row, words.feedback, () => send("feedback"));
  button(row, words.reload, () => send("refresh"));
  const actions = actionRow(box);
  button(actions, words.setup, () => show("settings"));
  button(actions, words.close, closePanel, "kw-primary");
}

function displayPanel() {
  if (modal) modal.remove();
  modal = null;
  if (!screen || !config) return;
  modal = node(root, "shade");
  const box = node(modal, "box");
  const header = node(box, "row");
  lamp(header);
  node(header, "brand kw-grow", words.name);
  button(header, "×", closePanel, "kw-close");
  if (state.error) node(box, "warning", failure(state.error));
  if (screen === "details") details(box);
  else if (screen === "settings") settingsPanel(box);
  else if (screen === "language") languagePanel(box);
  else wizard(box);
  const size = box.getBoundingClientRect();
  const area = root.getBoundingClientRect();
  const scale = Math.min((area.width - 24) / size.width, (area.height - 24) / size.height, 1);
  if (scale > 0 && scale < 1) box.style.transform = "scale(" + scale + ")";
  modal.addEventListener("mousedown", e => e.stopPropagation());
  modal.addEventListener("mouseup", e => e.stopPropagation());
  modal.addEventListener("click", e => {
    e.stopPropagation();
    if (e.target === modal) closePanel();
  });
}

function findModel() {
  if (!window.subViews) return null;
  for (const id of window.subViews.ids()) {
    const view = window.subViews.get(id);
    if (view && view.model && view.model.kahanetsWot) return view.model.kahanetsWot;
  }
  return null;
}

function unwrap(value) {
  return String(value && typeof value === "object" ? value.value : value);
}

function sync() {
  if (drag) {
    renderAfterDrag = true;
    return;
  }
  const pageNode = document.querySelector('[class*="HangarScreen_hangarPage_"]');
  model = pageNode && findModel();
  if (!model) {
    if (root.parentNode) root.remove();
    screen = "";
    previousJson = "";
    return;
  }
  const raw = unwrap(model.stateJson);
  const index = unwrap(model.indexJson);
  if (raw === previousJson && index === previousIndex) {
    positionWidget();
    return;
  }
  try {
    const next = JSON.parse(raw);
    if (!next.config) return;
    if (index !== previousIndex) providers = JSON.parse(index || "[]");
    justSaved = screen === "pick" && state.confirmation !== next.confirmation;
    if (justSaved) {
      screen = "details";
      page = 0;
    }
    state = next;
    config = next.config;
    words = copy[state.language] || copy.en;
    setTextLanguage(root, state.language);
    localPosition = null;
    if (!root.parentNode) document.body.appendChild(root);
    drawWidget();
    displayPanel();
    previousJson = raw;
    previousIndex = index;
  } catch (error) {
    console.error("[Kahanets] Could not display hangar data", error);
  }
}

engine.whenReady.then(() => {
  if (window.kahanetsWotLoaded) return;
  window.kahanetsWotLoaded = true;
  document.addEventListener("keydown", event => {
    if (event.keyCode !== 27 && event.key !== "Escape") return;
    if (!screen && !drag) return;
    event.preventDefault();
    event.stopPropagation();
    if (drag) cancelDrag();
    else closePanel();
  }, true);
  window.addEventListener("resize", () => {
    cancelDrag();
    positionWidget();
    if (screen) displayPanel();
  });
  window.engine.on("subViews.onAdded", sync);
  window.setInterval(sync, 500);
  sync();
});
