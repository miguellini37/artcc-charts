"use strict";
// The first page: search, and the visitor's own centers above the others.
(() => {
  function drawCenters() {
    const picked = pickedCenters();
    const last = store.get(`${SAVED}center`);
    const tiles = [...document.querySelectorAll("[data-tile]")].sort((a, b) => a.dataset.tile < b.dataset.tile ? -1 : 1);
    for (const tile of tiles) {
      const id = tile.dataset.tile;
      document.getElementById(picked.includes(id) ? "own-centers" : "other-centers").append(tile);
      tile.classList.toggle("last", id === last);
    }
    document.getElementById("last-note").hidden = !document.querySelector("#other-centers .last");
    document.getElementById("own").hidden = picked.length === 0;
    document.getElementById("other").hidden = picked.length === tiles.length;
    document.getElementById("other-title").textContent = picked.length ? "All other centers" : "Pick a center";
  }
  setUpSearch();
  drawCenters();
  window.addEventListener("storage", drawCenters);
  window.addEventListener("pageshow", drawCenters);
})();
