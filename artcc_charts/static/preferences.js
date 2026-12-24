"use strict";
// The Preferences page. app.js reads the same storage keys.
(() => {
  const PREFIX = SAVED; // from head.html. Every key this site stores starts with it
  const CODES_KEY = `${SAVED}codes.`; // plus a center: that center's own choice
  const MENU_KEY = `${SAVED}menu-centers`; // a list of center codes, or nothing to show them all
  const SETTINGS = {
    codes: { key: `${SAVED}default-codes`, fallback: "faa" },
    order: { key: `${SAVED}center-order`, fallback: "code" },
    colors: { key: `${SAVED}colors`, fallback: "dark" },
    text: { key: `${SAVED}text-size`, fallback: "normal" },
  };
  const $ = (id) => document.getElementById(id);

  const get = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
  function change(action) {
    let worked = true;
    try { action(localStorage); } catch { worked = false; }
    $("storage-off").hidden = worked;
    $("saved").hidden = !worked;
    return worked;
  }
  const removeAll = (prefix) => change((storage) =>
    Object.keys(storage).filter((key) => key.startsWith(prefix)).forEach((key) => storage.removeItem(key)));

  // ---- Centers in the menu ----
  const menuBoxes = Object.entries(SITE.centers).sort().map(([id, name]) => {
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = id;
    box.onchange = () => saveMenu(menuBoxes.filter((other) => other.checked).map((other) => other.value));
    const label = document.createElement("label");
    const tile = document.createElement("span");
    const code = document.createElement("b");
    const words = document.createElement("small");
    code.textContent = id;
    words.textContent = name;
    tile.append(code, " ", words);
    label.append(box, tile);
    $("menu-centers").append(label);
    return box;
  });
  function countPicked() {
    const count = menuBoxes.filter((box) => box.checked).length;
    $("menu-all").hidden = count === 0;
    $("menu-all").textContent = `${count} picked. Clear`;
  }
  function saveMenu(centers) {
    change((storage) => { if (centers.length) storage.setItem(MENU_KEY, JSON.stringify(centers)); else storage.removeItem(MENU_KEY); });
    countPicked();
    $("clear-done").textContent = "";
  }
  $("menu-all").onclick = () => { saveMenu([]); draw(); menuBoxes[0].focus(); };
  function drawMenu() {
    let saved;
    try { saved = JSON.parse(get(MENU_KEY)); } catch { /* unreadable, so none are picked */ }
    menuBoxes.forEach((box) => { box.checked = Array.isArray(saved) && saved.includes(box.value); });
    countPicked();
  }

  function draw() {
    applyLook(); // defined in head.html
    for (const [name, { key, fallback }] of Object.entries(SETTINGS)) {
      const inputs = [...document.getElementsByName(name)];
      const saved = inputs.find((input) => input.value === get(key));
      (saved ?? inputs.find((input) => input.value === fallback)).checked = true;
    }
    drawMenu();
    const own = Object.keys(SITE.centers).filter((center) => get(CODES_KEY + center));
    $("overrides").hidden = own.length === 0;
    $("overrides").querySelector("p").textContent =
      `Centers with their own choice: ${own.map((center) => `${center} ${get(CODES_KEY + center).toUpperCase()}`).join(", ")}.`;
  }

  for (const [name, { key }] of Object.entries(SETTINGS)) {
    document.getElementsByName(name).forEach((input) => {
      input.onchange = () => { change((storage) => storage.setItem(key, input.value)); applyLook(); $("clear-done").textContent = ""; };
    });
  }
  $("overrides").querySelector("button").onclick = () => { removeAll(CODES_KEY); draw(); };

  function askToClear(asking) {
    $("clear-ask").hidden = asking;
    $("clear-confirm").hidden = !asking;
    $("clear-done").textContent = "";
    $(asking ? "clear-no" : "clear-ask").focus();
  }
  $("clear-ask").onclick = () => askToClear(true);
  $("clear-no").onclick = () => askToClear(false);
  $("clear-yes").onclick = () => {
    const cleared = removeAll(PREFIX);
    try { sessionStorage.removeItem(`${PREFIX}flyer`); } catch { /* storage is off */ }
    askToClear(false);
    if (cleared) $("clear-done").textContent = "Stored data cleared.";
    draw();
  };

  window.addEventListener("storage", draw);
  window.addEventListener("pageshow", draw); // also after Back, when browsers restore old form values
  change((storage) => storage.length);
  draw();
})();
