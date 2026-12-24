"use strict";
(() => {
  const CENTER = document.body.dataset.center;
  const SHORT_PIN_MS = 12 * 60 * 60 * 1000;
  // SAVED, from head.html, starts the name of everything saved in the browser.
  const PIN_KEY = `${SAVED}pins`;
  const RECENT_KEY = `${SAVED}recent`;
  const ORDER_KEY = `${SAVED}center-order`;
  const APPROACH_KEY = `${SAVED}approaches.`; // plus an airport: the approach kinds switched on there
  const MANY_APPROACHES = 20; // with more than this, the approaches get switches
  const FIRST_KINDS = ["ILS", "RNP"]; // the ones on until someone changes them
  const RECENT_SHOWN = 8;
  const RECENT_KEPT = 30; // for each center: spares, to fill the gap when a recent chart gets pinned
  const $ = (id) => document.getElementById(id);
  const phone = matchMedia("(max-width: 760px)");

  const chartsOf = async (center) => {
    if (!window.CHARTS[center]) await loadScript(`data/${center}.js`);
    return window.CHARTS[center];
  };

  // Only airports in the data, not names that every object has, such as "constructor".
  const airportIn = (center, id) => Object.hasOwn(window.CHARTS[center] ?? {}, id) ? window.CHARTS[center][id] : undefined;

  // ---- Chart identity ----
  // Departures and arrivals carry a revision number in their name (AALLE FOUR).
  // Leaving it out lets links and pins follow a chart into the next revision.
  const REVISION = /\s(ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE)(?=\s*(\(|,|$))/;
  const stableName = (type, name) => type === "dp" || type === "star" ? name.replace(REVISION, "") : name;
  const slug = (type, name) => stableName(type, name).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const hashOf = (airport, chart) => `#${airport}` + (chart ? `/${chart[0]}/${slug(chart[0], chart[1])}` : "");
  const findChart = (airport, type, name) => {
    const charts = airport?.charts.filter((c) => c[0] === type) ?? [];
    return charts.find((c) => c[1] === name) ?? charts.find((c) => slug(type, c[1]) === slug(type, name));
  };

  // ---- Airport codes ----
  function drawCodes() {
    const codes = codesFor(CENTER);
    document.querySelectorAll("[data-codes]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.codes === codes)));
    document.querySelectorAll("[data-airport]").forEach((tab) => { tab.textContent = codeOf(CENTER, tab.dataset.airport); });
    if (airportId) {
      document.title = `${codeOf(CENTER, airportId)} · ${CENTER}`;
      drawHeading();
    }
    drawEcho();
    const shown = document.querySelector("#viewer .title span");
    if (shown && openChart) shown.textContent = viewerTitle();
    drawPins();
  }
  document.querySelectorAll("[data-codes]").forEach((button) => {
    button.onclick = () => { store.set(CODES_KEY + CENTER, button.dataset.codes); drawCodes(); };
  });

  // ---- Charts with several pages ----
  // The FAA lists the later pages as charts of their own: AALLE FOUR (RNAV), CONT.1 is page 2.
  const pageOf = (name) => {
    const [, first, more] = name.match(/^(.+), CONT\.(\d+)$/) ?? [];
    return first ? { name: first, page: Number(more) + 1 } : { name, page: 1 };
  };
  // Charts grouped into lists of their pages. A later page whose first page is missing stands alone.
  function groupPages(charts) {
    const groups = [];
    for (const chart of charts) {
      const { name, page } = pageOf(chart[1]);
      const group = page > 1 && groups.find(([first]) => first[0] === chart[0] && first[1] === name);
      if (group) group.push(chart); else groups.push([chart]);
    }
    return groups;
  }
  const pagesOf = (center, airport, chart) =>
    groupPages(window.CHARTS[center][airport].charts).find((group) => group.includes(chart)) ?? [chart];

  // The last page opened of each chart, so that its button goes back there: { "DEN/star/sskii-rnav": 2 }.
  // Only later pages are stored, because a chart without an entry opens on its first page.
  const PAGES_KEY = `${SAVED}pages`;
  function readPages() {
    let saved;
    try { saved = JSON.parse(store.get(PAGES_KEY)); } catch { /* unreadable, start again */ }
    return saved && typeof saved === "object" && !Array.isArray(saved) ? saved : {};
  }
  const pagesId = (airport, [type, name]) => `${airport}/${type}/${slug(type, pageOf(name).name)}`;
  function rememberPage(center, airport, chart) {
    if (pagesOf(center, airport, chart).length < 2) return;
    const saved = readPages();
    const id = pagesId(airport, chart);
    const { page } = pageOf(chart[1]);
    if (page > 1) saved[id] = page; else delete saved[id];
    store.set(PAGES_KEY, JSON.stringify(saved));
  }
  function lastPage(airport, pages) {
    if (pages.length < 2) return pages[0];
    const page = readPages()[pagesId(airport, pages[0])];
    return pages.find((chart) => pageOf(chart[1]).page === page) ?? pages[0];
  }

  // Numbered links to each page of a chart, with the open one marked.
  function pageLinks(center, airport, pages) {
    const box = make("span", "pages");
    box.append(...pages.map((chart) => {
      const { name, page } = pageOf(chart[1]);
      const link = chartLink(center, airport, chart, String(page));
      link.setAttribute("aria-label", `${name}, page ${page}`);
      if (sameChart(openChart, center, airport, chart)) link.setAttribute("aria-current", "page");
      return link;
    }));
    return box;
  }

  // A real link, so that it can also be opened in a new tab.
  function chartLink(center, airport, chart, text) {
    const link = make("a", "", text);
    link.href = (center === CENTER ? "" : `${center}.html`) + hashOf(airport, chart);
    link.onclick = (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      view(center, airport, chart);
    };
    return link;
  }

  // ---- Kinds of approach ----
  // Airports with many approaches get a switch for each kind. The first match counts.
  const KINDS = [
    ["CONV", "Converging approaches", /CONVERGING/],
    ["SPEC", "Special ILS: CAT II, CAT III and SA CAT", /CAT I/],
    ["RNP", "RNAV (RNP)", /\(RNP\)/],
    ["GPS", "RNAV (GPS)", /^RNAV \(GPS\)/],
    ["VIS", "Charted visual approaches", /VISUAL/],
    ["ILS", "ILS, localizer and LDA", /^(HI-)?(ILS|LOC|LDA)/],
    ["VOR", "VOR, TACAN and NDB", /^(HI-)?(VOR|TACAN|NDB)/],
    ["OTH", "Other approaches", /^/],
  ];
  const KIND_ORDER = ["ILS", "SPEC", "CONV", "RNP", "GPS", "VOR", "VIS", "OTH"];
  const kindOf = (name) => KINDS.find(([, , test]) => test.test(name))[0];

  const unsavedKinds = {}; // by airport, used only while the browser blocks storage
  function savedKinds() {
    let list;
    try { list = JSON.parse(store.get(APPROACH_KEY + airportId)); } catch { /* unreadable, so start as usual */ }
    return Array.isArray(list) ? list : unsavedKinds[airportId];
  }
  function saveKinds(list, isUsual) {
    const key = APPROACH_KEY + airportId;
    const text = JSON.stringify(list);
    if (isUsual) store.remove(key); else store.set(key, text);
    unsavedKinds[airportId] = isUsual || store.get(key) === text ? undefined : list;
    drawCharts();
  }

  // The approaches to show, and their switches. Up to MANY_APPROACHES are all shown, without switches.
  function pickApproaches(groups) {
    if (groups.length <= MANY_APPROACHES) return { shown: groups };
    const present = KIND_ORDER.filter((kind) => groups.some(([[, name]]) => kindOf(name) === kind));
    const first = present.filter((kind) => FIRST_KINDS.includes(kind));
    const usual = first.length ? first : present;
    const saved = savedKinds();
    const on = saved ? present.filter((kind) => saved.includes(kind)) : usual;
    const allOn = on.length === present.length;
    const save = (kinds) => saveKinds(kinds, kinds.join() === usual.join());

    const switches = make("span", "switches");
    switches.setAttribute("role", "group");
    switches.setAttribute("aria-label", "Kinds of approach to show");
    const add = (kind, label, title, isOn, next) => {
      const button = make("button", "", label);
      button.title = title;
      button.dataset.kind = kind;
      button.setAttribute("aria-pressed", String(isOn));
      button.onclick = () => {
        save(next);
        // The list was redrawn, so give keyboard users their place back.
        document.querySelector(`.switches [data-kind="${kind}"]`)?.focus();
      };
      switches.append(button);
    };
    for (const kind of present) {
      // Where all of a kind share a letter, as in RNAV (GPS) Y at DEN, the switch shows it. Only with room to spare.
      const letters = new Set(groups.filter(([[, name]]) => kindOf(name) === kind).map(([[, name]]) => name.match(/\) ([S-Z]) /)?.[1]));
      const letter = present.length < 5 && (kind === "RNP" || kind === "GPS") && letters.size === 1 ? [...letters][0] : undefined;
      add(kind, letter ? `${kind} ${letter}` : kind, KINDS.find(([code]) => code === kind)[1], on.includes(kind),
        present.filter((other) => (other === kind) !== on.includes(other)));
    }
    add("ALL", "All", allOn ? "Go back to the usual kinds" : "Show every approach", allOn, allOn ? usual : present);
    return { shown: groups.filter(([[, name]]) => on.includes(kindOf(name))), switches };
  }

  // ---- Current page state ----
  let airportId = null;
  let openChart = null; // { center, airport, chart }
  let filter = "all";
  const chartTitle = (name = openChart.chart[1]) => `${codeOf(openChart.center, openChart.airport)} ${name}`;
  const sameChart = (a, center, airport, chart) =>
    a && a.center === center && a.airport === airport && a.chart[0] === chart[0] && a.chart[1] === chart[1];

  function showAirport(id) {
    const airport = airportIn(CENTER, id);
    if (!airport) return false;
    if (id !== airportId) filter = "all";
    airportId = id;
    document.title = `${codeOf(CENTER, id)} · ${CENTER}`;
    document.querySelectorAll("[data-airport]").forEach((tab) => {
      const active = tab.dataset.airport === id;
      tab.classList.toggle("active", active);
      if (active) tab.setAttribute("aria-current", "true"); else tab.removeAttribute("aria-current");
    });
    addEcho(id);
    drawHeading();
    drawFilters();
    drawCharts();
    $("list").scrollTop = 0;
    return true;
  }

  function drawHeading() {
    const tab = document.querySelector(`[data-airport="${CSS.escape(airportId)}"]`);
    const airspace = [...tab.classList].find((name) => name.startsWith("class-"));
    $("heading").replaceChildren(make("span", airspace, codeOf(CENTER, airportId)), ` - ${window.CHARTS[CENTER][airportId].name}`);
    $("heading").hidden = false;
  }

  function drawFilters() {
    const present = new Set(window.CHARTS[CENTER][airportId].charts.map((c) => c[0]));
    const box = $("filters");
    box.hidden = present.size < 2;
    box.replaceChildren(...[["all", "All"], ...Object.entries(SITE.types).filter(([t]) => present.has(t))].map(([type, label]) => {
      const button = make("button", "", SITE.short[type] ?? label);
      button.title = type === "all" ? "Show every chart" : `Show only ${label}`;
      button.setAttribute("aria-pressed", String(type === filter));
      button.onclick = () => { filter = type; drawFilters(); drawCharts(); };
      return button;
    }));
  }

  // Splits an approach name so that its runway stays in one piece: ILS OR LOC / RWY 16L.
  // CAT approaches split before the bracket instead, to fit on two lines.
  const splitName = (name) => /^.{1,16} \([^)]*CAT[^)]*\)$/.test(name) ? name.replace(/ (?=\([^)]*CAT)/, "\n") : name.replace(/ (?=RWYS? )/, "\n");

  function chartBox(pins, pages) {
    const [type, name] = pages[0];
    const open = pages.find((chart) => sameChart(openChart, CENTER, airportId, chart));
    const pinned = pages.find((chart) => pins.some((p) => pinMatches(p, CENTER, airportId, ...chart)));
    const last = lastPage(airportId, pages); // the page that the button itself opens
    const box = make("div", `chart t-${type}${open ? " active" : ""}`);
    const words = make("div");
    const link = chartLink(CENTER, airportId, last, splitName(name));
    link.className = "open";
    words.append(link);
    if (pages.length > 1) words.append(" ", pageLinks(CENTER, airportId, pages));
    box.append(words, pinButton(pins, open ?? pinned ?? last));
    return box;
  }

  function drawCharts() {
    if (!airportId) return;
    const pins = readPins();
    const charts = window.CHARTS[CENTER][airportId].charts;
    $("charts").replaceChildren(...Object.entries(SITE.types).flatMap(([type, label]) => {
      const groups = groupPages(charts.filter((c) => c[0] === type));
      if (!groups.length || (filter !== "all" && filter !== type)) return [];
      const { shown, switches } = type === "iap" ? pickApproaches(groups) : { shown: groups };
      const heading = make("div", `kind t-${type}`);
      heading.append(make("h2", "", label), make("small", "", switches ? `${shown.length}/${groups.length}` : groups.length));
      if (switches) heading.append(switches);
      const boxes = make("div", "boxes");
      boxes.append(...shown.map((pages) => chartBox(pins, pages)));
      return [heading, boxes];
    }));
  }

  function view(center, airport, chart) {
    const url = SITE.base + encodeURIComponent(chart[2]);
    // Phones cannot show a PDF inside a page, so the chart gets its own tab.
    if (phone.matches) window.open(url, "_blank", "noopener");
    openChart = { center, airport, chart };
    if (center === CENTER && airport === airportId) history.replaceState(null, "", hashOf(airport, chart));
    addRecent(center, airport, chart);
    rememberPage(center, airport, chart);
    drawViewer(url);
    drawCharts();
    drawPins();
  }

  // The page buttons beside it show which page is open, so the title leaves that out.
  const viewerTitle = () => {
    const { center, airport, chart } = openChart;
    return chartTitle(pagesOf(center, airport, chart).length > 1 ? pageOf(chart[1]).name : chart[1]);
  };

  function drawViewer(url) {
    const title = make("div", "title");
    const { center, airport, chart } = openChart;
    const pages = pagesOf(center, airport, chart);
    title.append(make("span", "", viewerTitle()));
    if (pages.length > 1) title.append(make("span", "page-label", "Page:"), pageLinks(center, airport, pages));
    if (SITE.carried?.includes(chart[2])) {
      title.append(make("small", "", `Not changed for cycle ${SITE.cycle}. The dates printed on it are older.`));
    }
    const link = make("a", "at-faa", "Open at FAA");
    link.href = SITE.faa ? SITE.faa + encodeURIComponent(chart[2]) : url; // set in an offline copy
    link.target = "_blank";
    link.rel = "noopener";
    title.append(link);
    const pdf = make("object");
    pdf.type = "application/pdf";
    pdf.data = `${url}#navpanes=0`; // without the list of pages at the side, in Chrome and Edge
    pdf.setAttribute("aria-label", chartTitle());
    pdf.append(make("p", "", "This browser cannot show the chart here. Use the link above to open it at the FAA."));
    $("viewer").replaceChildren(title, pdf);
  }

  // ---- Pins ----
  // A pin is { center, airport, type, name, expires }. No expiry means long-term.
  function readList(key) {
    let list;
    try { list = JSON.parse(store.get(key)); } catch { /* unreadable, start again */ }
    // Skip damaged entries, so that one cannot stop the page.
    return Array.isArray(list) ? list.filter((p) => p && Object.hasOwn(SITE.centers, p.center)
      && Object.hasOwn(SITE.types, p.type) && typeof p.airport === "string" && typeof p.name === "string") : [];
  }
  const readPins = () => readList(PIN_KEY).filter((p) => !p.expires || p.expires > Date.now());
  const pinMatches = (p, center, airport, type, name) =>
    p.center === center && p.airport === airport && p.type === type && slug(type, p.name) === slug(type, name);

  function writePins(pins) {
    store.set(PIN_KEY, JSON.stringify(pins));
    drawCharts();
    drawPins();
  }

  const shortPin = (center, airport, type, name) => ({ center, airport, type, name, expires: Date.now() + SHORT_PIN_MS });

  // ---- Recent charts ----
  // The last charts opened in this center, except pinned ones: { center, airport, type, name, opened, added }.
  // Each center keeps its own, with no time limit.
  // "opened" decides which are shown. "added" keeps each one in place while it is shown,
  // so that going back and forth between two charts does not shuffle the row.
  function shownRecents(pins) {
    return readList(RECENT_KEY)
      .filter((r) => r.center === CENTER && findChart(airportIn(CENTER, r.airport), r.type, r.name)) // skip withdrawn charts
      .filter((r) => !pins.some((p) => pinMatches(p, r.center, r.airport, r.type, r.name)))
      .sort((a, b) => b.opened - a.opened).slice(0, RECENT_SHOWN)
      .sort((a, b) => b.added - a.added);
  }
  function addRecent(center, airport, [type, name]) {
    const now = Date.now();
    const same = (r) => pinMatches(r, center, airport, type, name);
    const added = shownRecents(readPins()).find(same)?.added ?? now;
    const recents = readList(RECENT_KEY);
    const others = recents.filter((r) => r.center === center && !same(r)).sort((a, b) => b.opened - a.opened);
    store.set(RECENT_KEY, JSON.stringify([
      { center, airport, type, name, opened: now, added },
      ...others.slice(0, RECENT_KEPT - 1),
      ...recents.filter((r) => r.center !== center),
    ]));
  }

  // Each click moves a chart on: not pinned, short-term, long-term, not pinned.
  function cyclePin([type, name]) {
    const pins = readPins();
    const at = pins.findIndex((p) => pinMatches(p, CENTER, airportId, type, name));
    if (at < 0) pins.push(shortPin(CENTER, airportId, type, name));
    else if (pins[at].expires) pins[at] = { ...pins[at], expires: null };
    else pins.splice(at, 1);
    writePins(pins);
  }

  const PIN_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 1.5h6l-1 5 2.5 3h-9l2.5-3zM8 9.5v5"/></svg>';
  function pinButton(pins, chart) {
    const [type, name] = chart;
    const pin = pins.find((p) => pinMatches(p, CENTER, airportId, type, name));
    const state = !pin ? "" : pin.expires ? "short" : "long";
    const label = { "": "Pin for 12 hours", short: "Pinned for 12 hours. Click to keep it", long: "Pinned until removed. Click to remove" }[state];
    const button = make("button", `set-pin ${state && "on"} ${state}`);
    button.title = label;
    button.setAttribute("aria-label", `${name}: ${label}`);
    button.innerHTML = PIN_ICON;
    button.dataset.chart = `${type}/${slug(type, name)}`;
    button.onclick = () => {
      cyclePin(chart);
      // The list was redrawn, so give keyboard users their place back.
      document.querySelector(`.chart [data-chart="${button.dataset.chart}"]`)?.focus();
    };
    return button;
  }

  function clearButton() {
    const clear = make("button", "", "Clear short-term");
    clear.id = "clear-short";
    clear.onclick = () => writePins(readPins().filter((p) => !p.expires));
    return clear;
  }

  let pinDraw = 0;
  async function drawPins() {
    const draw = ++pinDraw;
    const pins = readPins();
    const recents = shownRecents(pins);
    const centers = [...new Set(pins.map((p) => p.center))];
    const failed = new Set();
    await Promise.all(centers.map((c) => chartsOf(c).catch(() => failed.add(c))));
    if (draw !== pinDraw) return; // a newer redraw has started

    const nodes = pins.map((pin) => {
      const chart = failed.has(pin.center) ? undefined : findChart(airportIn(pin.center, pin.airport), pin.type, pin.name);
      const box = make("span", `pin t-${pin.type} ${pin.expires ? "short" : "long"}`);
      const open = make("button");
      open.append(make("b", "", codeOf(pin.center, pin.airport)), ` ${chart ? chart[1] : pin.name}`);
      if (pin.expires) {
        const hours = Math.max(1, Math.ceil((pin.expires - Date.now()) / 3600000));
        open.append(" ", make("small", "", `${hours}h`));
      }
      if (chart) {
        open.title = pin.expires ? "Short-term pin" : "Long-term pin";
        open.onclick = () => view(pin.center, pin.airport, chart);
        if (sameChart(openChart, pin.center, pin.airport, chart)) box.classList.add("active");
      } else {
        const why = failed.has(pin.center) ? "Could not load this chart. Reload the page to try again."
          : `${pin.airport} ${pin.name} is not in FAA cycle ${SITE.cycle}. It may have been withdrawn or renamed.`;
        box.classList.add("gone");
        open.title = why;
        open.onclick = () => { openChart = null; $("viewer").replaceChildren(make("p", "hint", why)); drawCharts(); drawPins(); };
      }
      const remove = make("button", "", "×");
      remove.title = "Remove pin";
      remove.setAttribute("aria-label", `Remove pin: ${pin.airport} ${pin.name}`);
      remove.onclick = () => writePins(readPins().filter((p) => !pinMatches(p, pin.center, pin.airport, pin.type, pin.name)));
      box.append(open, remove);
      return box;
    });
    const recentNodes = recents.map(({ center, airport, type, name }) => {
      const chart = findChart(airportIn(center, airport), type, name);
      const box = make("span", `pin recent t-${type}`);
      if (sameChart(openChart, center, airport, chart)) box.classList.add("active");
      const open = make("button");
      open.append(make("b", "", codeOf(center, airport)), ` ${chart[1]}`);
      open.title = "Recently opened";
      open.onclick = () => view(center, airport, chart);
      const keep = make("button", "set-pin");
      keep.title = "Pin for 12 hours";
      keep.setAttribute("aria-label", `Pin for 12 hours: ${airport} ${chart[1]}`);
      keep.innerHTML = PIN_ICON;
      keep.onclick = () => writePins([...readPins(), shortPin(center, airport, type, chart[1])]);
      box.append(open, keep);
      return box;
    });
    if (pins.some((p) => p.expires)) nodes.push(clearButton());
    $("pins").replaceChildren(...nodes);
    $("pins").hidden = nodes.length === 0;
    $("recent").replaceChildren(...recentNodes);
    $("recent").hidden = recentNodes.length === 0;
  }

  // ---- Airport rows, links and page start ----
  function toggleEcho(open) {
    if (!$("echo-toggle")) return;
    $("echo").hidden = !open;
    $("echo-toggle").setAttribute("aria-expanded", String(open));
  }
  $("echo-toggle")?.addEventListener("click", () => toggleEcho($("echo").hidden));
  function pickAirport(id) {
    if (id === airportId) return;
    history.pushState(null, "", hashOf(id));
    showAirport(id);
  }
  document.querySelectorAll("[data-airport]").forEach((tab) => { tab.onclick = () => pickAirport(tab.dataset.airport); });

  // Before the ECHO button: this center's pinned ECHO airports, then the last ones opened. Both are in
  // the order of the full ECHO list, where codes that start with a number come last.
  // Recent ones are stored newest first. A pin is { airport, expires }, with no expiry if long-term.
  const ECHO_KEY = `${SAVED}echo.${CENTER}`;
  const ECHO_PIN_KEY = `${SAVED}echo-pins.${CENTER}`;
  const ECHO_SHOWN = 6;
  const ECHO_KEPT = 30; // spares, to fill the gap when a recent airport gets pinned
  const isEcho = (id) => typeof id === "string" && Boolean(document.querySelector(`#echo [data-airport="${CSS.escape(id)}"]`));
  function readEcho(key) {
    let list;
    try { list = JSON.parse(store.get(key)); } catch { /* unreadable, start again */ }
    return Array.isArray(list) ? list : [];
  }
  const recentEcho = () => readEcho(ECHO_KEY).filter(isEcho);
  const echoPins = () => readEcho(ECHO_PIN_KEY).filter((p) => isEcho(p?.airport) && (!p.expires || p.expires > Date.now()));
  function addEcho(id) {
    if (isEcho(id)) {
      store.set(ECHO_KEY, JSON.stringify([id, ...recentEcho().filter((other) => other !== id)].slice(0, ECHO_KEPT)));
      if (!recentEcho().includes(id)) toggleEcho(true); // storage is off, so show it in the full list
    }
    drawEcho();
  }
  // Each click moves an airport on, as with charts: not pinned, short-term, long-term, not pinned.
  $("pin-airport").onclick = () => {
    const pins = echoPins();
    const at = pins.findIndex((p) => p.airport === airportId);
    if (at < 0) pins.push({ airport: airportId, expires: Date.now() + SHORT_PIN_MS });
    else if (pins[at].expires) pins[at] = { airport: airportId, expires: null };
    else pins.splice(at, 1);
    store.set(ECHO_PIN_KEY, JSON.stringify(pins));
    drawEcho();
  };
  function drawEcho() {
    const box = $("echo-recent");
    if (!box) return; // no ECHO airports in this center
    const pins = echoPins();
    const hoursLeft = (pin) => Math.max(1, Math.ceil((pin.expires - Date.now()) / 3600000));
    const focused = box.contains(document.activeElement) ? document.activeElement.dataset.airport : null;
    const tabOf = (id, pin) => {
      const tab = make("button", "tab class-e", codeOf(CENTER, id));
      tab.dataset.airport = id;
      tab.title = window.CHARTS[CENTER][id].name;
      if (pin) tab.title += pin.expires ? `. Pinned, ${hoursLeft(pin)}h left` : ". Pinned until removed";
      if (id === airportId) { tab.classList.add("active"); tab.setAttribute("aria-current", "true"); }
      tab.onclick = () => pickAirport(id);
      return tab;
    };
    const order = [...document.querySelectorAll("#echo [data-airport]")].map((tab) => tab.dataset.airport);
    const asListed = (a, b) => order.indexOf(a.dataset.airport) - order.indexOf(b.dataset.airport);
    const tabs = [
      ...pins.map((pin) => tabOf(pin.airport, pin)).sort(asListed),
      ...recentEcho().filter((id) => !pins.some((p) => p.airport === id)).slice(0, ECHO_SHOWN).map((id) => tabOf(id)).sort(asListed),
    ];
    box.replaceChildren(...tabs);
    tabs.find((tab) => tab.dataset.airport === focused)?.focus();

    const button = $("pin-airport");
    const pin = pins.find((p) => p.airport === airportId);
    button.hidden = !isEcho(airportId);
    button.className = `set-pin ${!pin ? "" : pin.expires ? "on short" : "on long"}`;
    button.innerHTML = PIN_ICON;
    button.append(!pin ? "Pin airport" : pin.expires ? `Pinned ${hoursLeft(pin)}h` : "Pinned");
    button.title = !pin ? "Pin for 12 hours" : pin.expires ? "Pinned for 12 hours. Click to keep it" : "Pinned until removed. Click to remove";
  }
  let allCenters = false; // true once More is chosen
  function drawCenterMenu() {
    const byName = store.get(ORDER_KEY) === "name";
    const label = ([id, name]) => byName ? `${name} ${id}` : `${id} ${name}`;
    const options = Object.entries(SITE.centers).map((center) => new Option(label(center), center[0]));
    options.sort((a, b) => a.text < b.text ? -1 : 1);
    const picked = pickedCenters();
    const isShown = (option) => !picked.length || option.value === CENTER || picked.includes(option.value);
    const others = options.filter((option) => !isShown(option));
    $("center").replaceChildren(...options.filter(isShown));
    if (others.length && allCenters) {
      const group = make("optgroup");
      group.label = "More ARTCCs";
      group.append(...others);
      $("center").append(group);
    } else if (others.length) $("center").append(new Option("More…", "more"));
    $("center").value = CENTER; // browsers may restore an old choice on Back
  }
  $("center").onchange = (event) => {
    if (event.target.value !== "more") { location.href = `${event.target.value}.html`; return; }
    allCenters = true;
    drawCenterMenu();
    // Open the menu again with the full list. Where the browser does not allow it, the next click does.
    try { event.target.showPicker(); } catch { /* not allowed */ }
  };

  function openFromLink() {
    let parts;
    try { parts = decodeURIComponent(location.hash.slice(1)).split("/"); } catch { return; }
    const [code, type, name] = parts;
    if (!code) return;
    const airports = window.CHARTS[CENTER];
    const id = airports[code.toUpperCase()] ? code.toUpperCase()
      : Object.keys(airports).find((key) => airports[key].icao === code.toUpperCase()) ?? code;
    if (!showAirport(id)) {
      $("charts").replaceChildren(make("p", "hint", `${id} is not in ${CENTER}, or has no charts. Try the search.`));
      return;
    }
    if (!type) return;
    const chart = window.CHARTS[CENTER][airportId].charts.find((c) => c[0] === type && slug(c[0], c[1]) === name);
    if (!chart) $("viewer").replaceChildren(make("p", "hint", `That chart is not in FAA cycle ${SITE.cycle}. It may have been withdrawn or renamed.`));
    else if (!phone.matches) view(CENTER, airportId, chart);
  }

  function checkExpiry() {
    const late = markCycle(); // from footer.html
    $("expired").hidden = !late;
    if (late) $("expired").textContent = `These charts expired on ${SITE.end.slice(0, 10)}. Do not rely on them until the site updates.`;
  }

  window.addEventListener("hashchange", openFromLink);
  window.addEventListener("popstate", () => { if (!location.hash) location.reload(); });
  // Something stored may have changed: in another tab, or on the Preferences page before going Back.
  const drawStored = () => { drawCenterMenu(); drawCharts(); drawCodes(); };
  window.addEventListener("storage", (event) => { if (event.key !== `${SAVED}center`) drawStored(); });
  window.addEventListener("pageshow", (event) => { if (event.persisted) drawStored(); });
  setInterval(() => { checkExpiry(); drawCharts(); drawPins(); drawEcho(); }, 5 * 60 * 1000);

  store.set(`${SAVED}center`, CENTER);
  setUpSearch(CENTER);
  drawCenterMenu();
  checkExpiry();
  openFromLink();
  drawCodes();
})();
