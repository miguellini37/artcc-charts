"use strict";
// The first page: search, and the visitor's own centers above the others.
// The tiles themselves are in templates/index.html. This only moves and marks them.
// Going straight to the last center used, and the flyer, are in index.html and flyer.html.
(() => {
  // Sorts the tiles into "Your centers" (picked on the Preferences page) and the rest.
  function drawCenters() {
    const picked = pickedCenters();
    const last = store.get(`${STORAGE_PREFIX}center`);
    const tiles = [...document.querySelectorAll("[data-tile]")].sort((a, b) => a.dataset.tile < b.dataset.tile ? -1 : 1);
    for (const tile of tiles) {
      const id = tile.dataset.tile;
      document.getElementById(picked.includes(id) ? "own-centers" : "other-centers").append(tile);
      // Outlines the last center used. app.js saves it each time a center is opened.
      tile.classList.toggle("last", id === last);
    }
    document.getElementById("last-note").hidden = !document.querySelector("#other-centers .last");
    // Hide a section that has no tiles.
    document.getElementById("own").hidden = picked.length === 0;
    document.getElementById("other").hidden = picked.length === tiles.length;
    document.getElementById("other-title").textContent = picked.length ? "All other centers" : "Pick a center";
  }
  setUpSearch();
  drawCenters();
  // Draw again when another tab changes a setting, and when the visitor comes back to this page.
  window.addEventListener("storage", drawCenters);
  window.addEventListener("pageshow", drawCenters);
})();
