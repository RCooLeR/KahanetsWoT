// Minimal Gameface host. Exercise the same CSS, model discovery and commands as the packaged widget.
(() => {
  const config = { language: "auto", placement: "underBattle", positions: {}, selected: null,
    hangar: true, battle: true, leadMinutes: [15, 5] };
  const state = { config, language: "en", clientLanguage: "en", offeredLeads: [15, 10, 5],
    confirmation: 0, view: null, error: "", problem: "" };
  const queues = Array.from({ length: 35 }, (_, n) => ({ id: (n + 1) + ".1", name: (n + 1) + ".1" }));
  const providers = ["A", "B", "C"].map((name, i) => ({
    id: "p" + i, region: { uk: i === 2 ? "Two" : "One" }, name: { uk: name }, queues
  }));
  const actions = [];
  let sync;
  const model = {
    get stateJson() { return { value: JSON.stringify(state) }; },
    get indexJson() { return JSON.stringify(providers); },
    onAction(command) {
      actions.push(command);
      if (command.action === "select") {
        const p = providers.find(item => item.id === command.supplier);
        config.selected = { label: command.queue, queue: command.queue, supplier: p.id, region: p.region, provider: p.name };
        state.confirmation++;
        state.view = { state: "offSoon", minutes: 15, time: "16:00", now: "15:45",
          today: [{ from: "16:00", to: "20:00", kind: "planned" }] };
      }
      if (command.action === "placement") config.placement = command.value;
      if (command.action === "language") {
        config.language = command.value;
        state.language = command.value === "auto" ? state.clientLanguage : command.value;
      }
      if (command.action === "leadMinutes") {
        config.leadMinutes = state.offeredLeads.filter(n => config.leadMinutes.includes(n) !== (n === command.value));
      }
      if (command.action === "move") config.positions[command.value] = [command.x, command.y];
      if (command.action === "reset") delete config.positions[command.value];
    }
  };
  window.engine = { whenReady: Promise.resolve(), on: (name, callback) => { sync = callback; } };
  window.subViews = { ids: () => [10], get: () => ({ model: { kahanetsWot: model } }) };
  const get = selector => document.querySelector(selector);
  const widget = () => get(".kw-widget");
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  const activeLeads = () => [...document.querySelectorAll('.kw-leads [aria-pressed="true"]')]
    .map(el => el.textContent.match(/\d+/)[0]).join(",");
  const click = label => {
    const el = [...document.querySelectorAll(".kw-button")].find(b => b.textContent === label);
    check(el, "Missing control " + label);
    el.click();
    sync();
  };
  function chooseLanguage(code) {
    const words = copy[state.language];
    click(words.language + "  ·  " + words.label + "   ›");
    if (code === "auto") {
      click(words.automatic + "  ·  " + copy[state.clientLanguage].label);
    } else {
      while (get(".kw-pages .kw-button:first-child:not(.kw-disabled)")) click("‹");
      while (![...document.querySelectorAll(".kw-languages .kw-button")].some(el => el.textContent === copy[code].label)) {
        check(get(".kw-pages .kw-button:last-child:not(.kw-disabled)"), "Missing language " + code);
        click("›");
      }
      click(copy[code].label);
    }
    check(get(".kw-title").textContent === copy[state.language].setup, "Wrong settings translation");
  }
  function dragTo(x, y) {
    const rect = widget().getBoundingClientRect();
    const event = (target, name, clientX, clientY) => target.dispatchEvent(new MouseEvent(name,
      { clientX, clientY, button: 0, bubbles: true, cancelable: true }));
    event(widget(), "mousedown", rect.left + 2, rect.top + 2);
    event(document, "mousemove", x + 2, y + 2);
    event(document, "mouseup", x + 2, y + 2);
    widget().click();
    check(!get(".kw-shade"), "Dragging opened settings");
    sync();
  }
  function inside() {
    const rect = widget().getBoundingClientRect();
    const target = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
    check(widget().contains(target), "Another layer intercepts countdown clicks");
    check(rect.width > 0 && rect.left >= 0 && rect.top >= 70 &&
      rect.bottom <= get(".Page_carousel_test").getBoundingClientRect().top &&
      rect.right <= innerWidth, "Widget overlaps the header or vehicle carousel");
  }
  function run() {
    check(widget().classList.contains("kw-underBattle"), "Wrong default");
    inside();
    widget().click();
    click("One    ›");
    click("A    ›");
    click("›");
    click("20.1");
    state.error = "http403";
    sync();
    check(get(".kw-warning").textContent.includes("HTTP 403"), "HTTP status not shown");
    state.error = "";
    sync();
    click("Save  20.1");
    check(get(".kw-box").textContent.includes("Queue saved"), "No confirmation");
    click("Change queue");
    click("Two    ›");
    click("4.1");
    click("×");
    sync();
    check(config.selected.queue === "20.1", "Cancel switched queue");
    check(actions.filter(a => a.action === "select").length === 1, "Multiple selections");
    dragTo(50, 170);
    inside();
    check(Math.abs(widget().getBoundingClientRect().left - 50) < 2, "Drag ignored");
    widget().click();
    click("Settings");
    check(activeLeads() === "15,5", "Wrong reminder defaults");
    click("—   10 min");
    check(activeLeads() === "15,10,5", "Could not add a reminder");
    click("✓   15 min");
    click("✓   5 min");
    check(activeLeads() === "10", "Reminder toggles are not independent");
    click("Schedule card");
    click("×");
    check(!!get(".kw-track"), "Missing timeline");
    dragTo(10000, 10000);
    inside();
    widget().click();
    click("Settings");
    check(activeLeads() === "10", "Lost reminder settings");
    click("Status bar");
    click("×");
    inside();
    const carousel = get(".Page_carousel_test");
    carousel.style.height = "160rem";
    sync();
    inside();
    const rect = widget().getBoundingClientRect();
    document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2).click();
    click("Settings");
    click("×");
    carousel.style.height = "";
    sync();
    dragTo(-500, -500);
    inside();
    check(Object.keys(config.positions).length === 3, "Missing per-placement positions");
    widget().click();
    click("Settings");
    click("Reset position");
    check(Object.keys(config.positions).length === 2, "Reset changed another placement");
    click("Under Battle");
    click("×");
    check(Math.abs(widget().getBoundingClientRect().left - 50) < 2, "Position lost");
    document.documentElement.style.fontSize = "1.2px";
    window.dispatchEvent(new Event("resize"));
    inside();
    state.view.state = "emergency";
    sync();
    check(!widget().textContent.includes("15 min"), "False countdown");
    state.view.state = "offSoon";
    sync();
    check(widget().textContent.includes("15 min"), "Missing countdown");
    widget().click();
    click("Settings");
    chooseLanguage("uk");
    check(get(".kw-box").textContent.includes("Розташування"), "Language switch failed");
    chooseLanguage("auto");
    check(state.language === "en" && config.language === "auto", "Client language was not restored");
    chooseLanguage("uk");
    click("✓   10 хв");
    check(activeLeads() === "", "Could not turn off all timed reminders");
    click("—   15 хв");
    click("—   5 хв");
    check(activeLeads() === "15,5", "Could not re-enable timed reminders");
    click("×");
    check(widget().textContent.includes("15 хв"), "Ukrainian reminder");
    window.subViews.ids = () => [];
    sync();
    check(!widget(), "Detached UI remains visible");
    window.subViews.ids = () => [10];
    sync();
    inside();
    const query = new URLSearchParams(location.search);
    const preview = query.get("show");
    const code = query.get("lang");
    if (code) {
      widget().click();
      click(copy[state.language].setup);
      chooseLanguage(code);
      click("×");
      check(state.language === code && widget().textContent.includes(copy[code].offSoon), "Wrong widget language");
      config.selected.feedback = "available";
      config.selected.region = { uk: "Область", en: "Region", de: "Gebiet" };
      state.view.tomorrow = true;
      state.view.minutes = 1485;
      sync();
      widget().click();
      const region = code === "uk" ? "Область" : code === "de" ? "Gebiet" : "Region";
      check(get(".kw-box").textContent.includes(region), "Missing provider translation");
      check(get(".kw-box").textContent.includes(copy[code].feedback), "Missing feedback translation");
      click("×");
    }
    if (preview) {
      widget().click();
      const words = copy[state.language];
      if (preview === "settings" || preview === "languages") click(words.setup);
      if (preview === "languages") get(".kw-language").click();
      if (preview === "regions") {
        for (let i = 0; i < 10; i++) providers.push({ id: "region" + i,
          region: { uk: "Region " + i }, name: { uk: "Test provider" }, queues });
        sync();
        click(words.change);
      }
      if (preview === "wizard") {
        click(words.change);
        click("Two    ›");
      }
      const box = get(".kw-box").getBoundingClientRect();
      check(box.left >= 0 && box.top >= 0 && box.right <= innerWidth && box.bottom <= innerHeight,
        "Dialog clipped");
    }
  }
  window.addEventListener("load", () => {
    const result = get("#result");
    try {
      run();
      result.textContent = "PASS";
    } catch (error) {
      result.textContent = "FAIL " + error.message;
    }
  });
})();
