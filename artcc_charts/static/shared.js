"use strict";
// Tools shared by the center pages (app.js) and the first page (index.js).
//
// The pages load their scripts in this order, and each uses what the ones before it made:
//   head.html (in the page)  STORAGE_PREFIX, the start of every storage key, and applyLook()
//   data/site.js             SITE: the cycle, the chart types and the centers
//   data/ZDV.js              CHARTS.ZDV, only on a center's page
//   shared.js                This file
//   app.js or index.js       The page itself
// The Preferences page does not load this file. preferences.js has its own storage code.
//
// The data files are written by artcc_charts/render.py. Search loads data/airports.js when it is
// first used: one list per airport, [identifier, ICAO code, name, city, state, center, airspace].

// Makes an HTML element: make("b", "code", "DEN") gives <b class="code">DEN</b>.
// The text is always shown as plain text, so names from the FAA cannot add HTML.
const make = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};

// Storage can be switched off in the browser. The site then works without memory.
const store = {
  get(key) { try { return localStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(key, value); } catch { /* not saved */ } },
  remove(key) { try { localStorage.removeItem(key); } catch { /* nothing saved */ } },
};

// Loads a data file by adding a <script> to the page, and waits for it: await loadScript("data/ZDV.js").
// Each file is loaded once. One that failed can be tried again. fetch() is not used because browsers
// block it when the site is opened from a folder, as an offline copy is.
const scripts = {};
const loadScript = (src) => scripts[src] ??= new Promise((resolve, reject) => {
  const node = make("script");
  node.src = src;
  node.onload = resolve;
  node.onerror = () => { delete scripts[src]; reject(new Error(`could not load ${src}`)); };
  document.head.append(node);
});

// ---- Airport codes ----
// Pins, links and data always use the FAA identifier. Only what is shown changes.
// Each center has its own setting, which also applies to its airports in pins and search.
// Until someone uses the switch there, it follows the default from the Preferences page.
const CODES_KEY = `${STORAGE_PREFIX}codes.`;
const DEFAULT_CODES_KEY = `${STORAGE_PREFIX}default-codes`;
// "faa" or "icao" for a center.
const codeStyleFor = (center) => (store.get(CODES_KEY + center) ?? store.get(DEFAULT_CODES_KEY)) === "icao" ? "icao" : "faa";
// The code to show for an airport: DEN or KDEN. Falls back to the FAA identifier if it has no ICAO
// code. The last value can be left out for airports of a center whose charts are loaded.
const displayCode = (center, id, icao = window.CHARTS?.[center]?.[id]?.icao) =>
  codeStyleFor(center) === "icao" && icao ? icao : id;

// The centers picked on the Preferences page, or none to list them all.
function pickedCenters() {
  let list;
  try { list = JSON.parse(store.get(`${STORAGE_PREFIX}menu-centers`)); } catch { /* unreadable, so list them all */ }
  return Array.isArray(list) ? list.filter((id) => Object.hasOwn(SITE.centers, id)) : [];
}

// ---- Search ----
// Airports in "here" come first. Without it, as on the first page, centers are found too.
// Both pages need elements with the ids "search" and "results".
function setUpSearch(here) {
  const input = document.getElementById("search");
  const results = document.getElementById("results");
  // What is typed now, in capitals, and what the results on the page were found for.
  const typed = () => input.value.trim().toUpperCase();
  let shownFor = null;
  // True after Enter was pressed before the results were there, as when typing DEN and Enter quickly.
  let openWhenFound = false;
  const close = () => { input.value = ""; results.hidden = true; shownFor = null; };

  // Centers whose code or name starts with what was typed. Only on the first page.
  function centerLinks(query) {
    if (here) return [];
    return Object.entries(SITE.centers).filter(([id, name]) => id.startsWith(query) || name.toUpperCase().startsWith(query))
      .map(([id, name]) => {
        const link = make("a");
        link.href = `${id}.html`;
        link.append(make("b", "", id), ` ${name} `, make("small", "", "ARTCC"));
        return link;
      });
  }

  // Airports that match, best first. query is in capitals, as all names in the FAA data are.
  function airportLinks(query) {
    // An exact identifier comes first wherever it is, then airports in this center.
    // How well an airport matches. Lower is better, and 9 means not at all.
    const rank = ({ id, icao, name, city }) =>
      id === query || icao === query ? 0 // the whole code
        : id.startsWith(query) || icao.startsWith(query) ? 1 // the start of a code
          : city.startsWith(query) || name.startsWith(query) ? 2 // the start of the city or name
            : `${city} ${name}`.includes(query) ? 3 // anywhere in them
              : 9;
    return window.AIRPORTS
      .map(([id, icao, name, city, state, center, airspace]) => ({ id, icao, name, city, state, center, airspace }))
      .map((airport) => [rank(airport), airport]).filter(([r]) => r < 9)
      // Each line only decides when the ones before it are equal. r and s are the ranks of a and b.
      .sort(([r, a], [s, b]) =>
        (r > 0) - (s > 0) // exact codes first
        || (a.center !== here) - (b.center !== here) // then airports in this center
        || r - s // then the better match
        || (a.airspace < b.airspace ? -1 : a.airspace > b.airspace ? 1 : 0)) // then Class B before C, D and E
      .map(([, { id, icao, name, city, state, center, airspace }]) => {
        const link = make("a");
        link.href = `${center}.html#${id}`;
        link.append(make("span", `class-${airspace.toLowerCase()}`, displayCode(center, id, icao)), ` ${name} `,
          make("small", "", [`${city}, ${state}`, icao && (displayCode(center, id, icao) === id ? icao : id), center].filter(Boolean).join(" · ")));
        return link;
      });
  }

  // Runs at every key press: finds the matches and shows the first 12.
  input.oninput = async () => {
    const query = typed();
    openWhenFound = false; // typing on takes back an Enter that is still waiting
    if (!query) { results.hidden = true; shownFor = null; return; }
    try { await loadScript("data/airports.js"); } catch {
      results.replaceChildren(make("p", "", "Search could not load. Reload the page to try again."));
      results.hidden = false;
      return;
    }
    // The visitor typed on while the airports were loading, and that key press shows its own results.
    if (query !== typed()) return;
    const links = [...centerLinks(query), ...airportLinks(query)].slice(0, 12);
    links[0]?.classList.add("selected");
    links.forEach((link) => { link.onclick = close; });
    results.replaceChildren(...links);
    if (!links.length) results.append(make("p", "", "No airport with charts matches."));
    results.hidden = false;
    shownFor = query;
    if (openWhenFound) { openWhenFound = false; links[0]?.click(); }
  };
  // Arrow keys move the highlight, Enter opens the highlighted result, and Escape clears the search.
  input.onkeydown = (event) => {
    const links = [...results.querySelectorAll("a")];
    const at = links.findIndex((a) => a.classList.contains("selected"));
    if (event.key === "Escape") close();
    else if (event.key === "Enter") {
      // The results may still be on their way, most of all on the first search, which loads the airports.
      if (shownFor === typed()) links[at]?.click(); else openWhenFound = Boolean(typed());
    }
    else if ((event.key === "ArrowDown" || event.key === "ArrowUp") && links.length) {
      event.preventDefault();
      links[at]?.classList.remove("selected");
      // The % wraps around: down from the last goes to the first, and up from the first to the last.
      links[(at + (event.key === "ArrowDown" ? 1 : links.length - 1)) % links.length].classList.add("selected");
    }
  };
  // A click anywhere else hides the results.
  document.addEventListener("click", (event) => { if (!event.target.closest(".search")) results.hidden = true; });
}
