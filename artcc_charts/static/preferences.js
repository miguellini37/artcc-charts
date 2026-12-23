"use strict";
// The Preferences page. app.js reads the same storage keys.
(() => {
  const PREFIX = SAVED; // from head.html. Every key this site stores starts with it
  const CODES_KEY = `${SAVED}codes.`; // plus a center: that center's own choice
  const SETTINGS = {
    codes: { key: `${SAVED}default-codes`, fallback: "faa" },
    order: { key: `${SAVED}center-order`, fallback: "code" },
    colors: { key: `${SAVED}colors`, fallback: "dark" },
  };
  const $ = (id) => document.getElementById(id);

  const get = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
  function change(action) {
    try { action(localStorage); $("storage-off").hidden = true; return true; } catch { $("storage-off").hidden = false; return false; }
  }
  const removeAll = (prefix) => change((storage) =>
    Object.keys(storage).filter((key) => key.startsWith(prefix)).forEach((key) => storage.removeItem(key)));

  function draw() {
    applyColors(); // defined in head.html
    for (const [name, { key, fallback }] of Object.entries(SETTINGS)) {
      const inputs = [...document.getElementsByName(name)];
      const saved = inputs.find((input) => input.value === get(key));
      (saved ?? inputs.find((input) => input.value === fallback)).checked = true;
    }
    const own = Object.keys(SITE.centers).filter((center) => get(CODES_KEY + center));
    $("overrides").hidden = own.length === 0;
    $("overrides").querySelector("p").textContent =
      `Centers with their own choice: ${own.map((center) => `${center} ${get(CODES_KEY + center).toUpperCase()}`).join(", ")}.`;
  }

  for (const [name, { key }] of Object.entries(SETTINGS)) {
    document.getElementsByName(name).forEach((input) => {
      input.onchange = () => { change((storage) => storage.setItem(key, input.value)); applyColors(); $("clear-done").textContent = ""; };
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
