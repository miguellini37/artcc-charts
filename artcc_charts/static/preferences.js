"use strict";
// The Preferences page. app.js reads the same storage keys.
//
// To add a setting with a few choices:
//   1. Add its radio buttons to templates/preferences.html, all with the same new name="...".
//   2. Add a line to SETTINGS below with that name. Saving and showing it then work by themselves.
//   3. Read the key where the setting should have an effect, such as in app.js.
//   4. List the key in README.md, under "What visitors' browsers save".
(() => {
  const PREFIX = SAVED; // from head.html. Every key this site stores starts with it
  const CODES_KEY = `${SAVED}codes.`; // plus a center: that center's own choice
  const MENU_KEY = `${SAVED}menu-centers`; // a list of center codes, or nothing to show them all
  // By the name of the radio buttons. The fallback is what applies until the visitor chooses, so it must
  // match the default in the code that uses the setting (head.html, shared.js or app.js).
  const SETTINGS = {
    codes: { key: `${SAVED}default-codes`, fallback: "faa" },
    order: { key: `${SAVED}center-order`, fallback: "code" },
    colors: { key: `${SAVED}colors`, fallback: "dark" },
    text: { key: `${SAVED}text-size`, fallback: "normal" },
  };
  // $("saved") is short for document.getElementById("saved").
  const $ = (id) => document.getElementById(id);

  // Reads a stored value, or null if there is none or the browser blocks storage.
  const get = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
  // Makes every change to storage, and shows at the top whether saving works. Gives true if it worked.
  function change(action) {
    let worked = true;
    try { action(localStorage); } catch { worked = false; }
    $("storage-off").hidden = worked;
    $("saved").hidden = !worked;
    return worked;
  }
  // Removes every stored value whose name starts with the prefix.
  const removeAll = (prefix) => change((storage) =>
    Object.keys(storage).filter((key) => key.startsWith(prefix)).forEach((key) => storage.removeItem(key)));

  // ---- Centers in the menu ----
  // Builds a checkbox tile for each center, and keeps the checkboxes in this list.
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
  // Shows "3 picked. Clear", or nothing when none are picked.
  function countPicked() {
    const count = menuBoxes.filter((box) => box.checked).length;
    $("menu-all").hidden = count === 0;
    $("menu-all").textContent = `${count} picked. Clear`;
  }
  // With none picked, nothing is stored, which means that the menu shows them all.
  function saveMenu(centers) {
    change((storage) => { if (centers.length) storage.setItem(MENU_KEY, JSON.stringify(centers)); else storage.removeItem(MENU_KEY); });
    countPicked();
    $("clear-done").textContent = "";
  }
  $("menu-all").onclick = () => { saveMenu([]); draw(); menuBoxes[0].focus(); };
  // Ticks the boxes to match what is stored.
  function drawMenu() {
    let saved;
    try { saved = JSON.parse(get(MENU_KEY)); } catch { /* unreadable, so none are picked */ }
    menuBoxes.forEach((box) => { box.checked = Array.isArray(saved) && saved.includes(box.value); });
    countPicked();
  }

  // Makes the whole page match what is stored.
  function draw() {
    applyLook(); // defined in head.html
    for (const [name, { key, fallback }] of Object.entries(SETTINGS)) {
      const inputs = [...document.getElementsByName(name)];
      const saved = inputs.find((input) => input.value === get(key));
      (saved ?? inputs.find((input) => input.value === fallback)).checked = true;
    }
    drawMenu();
    // Centers where the FAA/ICAO switch was used. That choice wins over the default set here.
    const own = Object.keys(SITE.centers).filter((center) => get(CODES_KEY + center));
    $("overrides").hidden = own.length === 0;
    $("overrides").querySelector("p").textContent =
      `Centers with their own choice: ${own.map((center) => `${center} ${get(CODES_KEY + center).toUpperCase()}`).join(", ")}.`;
  }

  // Save each radio button as soon as it is chosen.
  for (const [name, { key }] of Object.entries(SETTINGS)) {
    document.getElementsByName(name).forEach((input) => {
      input.onchange = () => { change((storage) => storage.setItem(key, input.value)); applyLook(); $("clear-done").textContent = ""; };
    });
  }
  // "Use the default for every center" forgets those choices.
  $("overrides").querySelector("button").onclick = () => { removeAll(CODES_KEY); draw(); };

  // ---- Clear stored data ----
  // Swaps between the "Clear stored data" button and the question that follows it.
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
    // The flyer also remembers that it was shown during this visit.
    try { sessionStorage.removeItem(`${PREFIX}flyer`); } catch { /* storage is off */ }
    askToClear(false);
    if (cleared) $("clear-done").textContent = "Stored data cleared.";
    draw();
  };

  window.addEventListener("storage", draw);
  window.addEventListener("pageshow", draw); // also after Back, when browsers restore old form values
  // Changes nothing. It only finds out whether the browser allows storage, and shows the message.
  change((storage) => storage.length);
  draw();
})();
