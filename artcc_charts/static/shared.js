"use strict";
// Tools shared by the center pages (app.js) and the first page (index.js).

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
const CODES_KEY = `${SAVED}codes.`;
const DEFAULT_CODES_KEY = `${SAVED}default-codes`;
const codesFor = (center) => (store.get(CODES_KEY + center) ?? store.get(DEFAULT_CODES_KEY)) === "icao" ? "icao" : "faa";
const codeOf = (center, id, icao = window.CHARTS?.[center]?.[id]?.icao) =>
  codesFor(center) === "icao" && icao ? icao : id;

// The centers picked on the Preferences page, or none to list them all.
function pickedCenters() {
  let list;
  try { list = JSON.parse(store.get(`${SAVED}menu-centers`)); } catch { /* unreadable, so list them all */ }
  return Array.isArray(list) ? list.filter((id) => Object.hasOwn(SITE.centers, id)) : [];
}

// ---- Search ----
// Airports in "here" come first. Without it, as on the first page, centers are found too.
function setUpSearch(here) {
  const input = document.getElementById("search");
  const results = document.getElementById("results");
  const close = () => { input.value = ""; results.hidden = true; };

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

  function airportLinks(query) {
    // An exact identifier comes first wherever it is, then airports in this center.
    const rank = ([id, icao, name, city]) =>
      id === query || icao === query ? 0 : id.startsWith(query) || icao.startsWith(query) ? 1
        : city.startsWith(query) || name.startsWith(query) ? 2 : `${city} ${name}`.includes(query) ? 3 : 9;
    return window.AIRPORTS.map((a) => [rank(a), a]).filter(([r]) => r < 9)
      .sort(([r, a], [s, b]) => (r > 0) - (s > 0) || (a[5] !== here) - (b[5] !== here) || r - s || (a[6] < b[6] ? -1 : a[6] > b[6] ? 1 : 0))
      .map(([, [id, icao, name, city, state, center, airspace]]) => {
        const link = make("a");
        link.href = `${center}.html#${id}`;
        link.append(make("span", `class-${airspace.toLowerCase()}`, codeOf(center, id, icao)), ` ${name} `,
          make("small", "", [`${city}, ${state}`, icao && (codeOf(center, id, icao) === id ? icao : id), center].filter(Boolean).join(" · ")));
        return link;
      });
  }

  input.oninput = async () => {
    const typed = () => input.value.trim().toUpperCase();
    const query = typed();
    if (!query) { results.hidden = true; return; }
    try { await loadScript("data/airports.js"); } catch {
      results.replaceChildren(make("p", "", "Search could not load. Reload the page to try again."));
      results.hidden = false;
      return;
    }
    if (query !== typed()) return;
    const links = [...centerLinks(query), ...airportLinks(query)].slice(0, 12);
    links[0]?.classList.add("selected");
    links.forEach((link) => { link.onclick = close; });
    results.replaceChildren(...links);
    if (!links.length) results.append(make("p", "", "No airport with charts matches."));
    results.hidden = false;
  };
  input.onkeydown = (event) => {
    const links = [...results.querySelectorAll("a")];
    const at = links.findIndex((a) => a.classList.contains("selected"));
    if (event.key === "Escape") close();
    else if (event.key === "Enter") links[at]?.click();
    else if ((event.key === "ArrowDown" || event.key === "ArrowUp") && links.length) {
      event.preventDefault();
      links[at]?.classList.remove("selected");
      links[(at + (event.key === "ArrowDown" ? 1 : links.length - 1)) % links.length].classList.add("selected");
    }
  };
  document.addEventListener("click", (event) => { if (!event.target.closest(".search")) results.hidden = true; });
}
