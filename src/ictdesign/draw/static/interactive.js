/* ictdesign.draw: optional interactivity for drawings written with to_svg(interactive=True).
 *
 * Parts that carry a Meta id (data-id) become focusable and selectable:
 *   - hover or focus marks a part with the class "is-hover", and any element on the page with
 *     data-draw-ref="<id>" (a table row, a list item) with "is-linked", and the other way round;
 *   - click, Enter or Space selects a part ("is-selected") and the <svg> fires a bubbling
 *     "draw:select" CustomEvent with detail {id, kind, data} (null detail when cleared);
 *     Escape clears the selection;
 *   - with data-draw-zoom on the <svg>, the wheel zooms about the pointer, dragging pans and a
 *     double click resets the view; shapes whose style has "scales" come and go with the scale on
 *     the screen, counted as CSS does, at 96 pixels to an inch of paper;
 *   - hover or focus shows a small tooltip (one shared <div class="draw-tooltip"
 *     role="tooltip">) with the part's title and its data, in place of the browser's <title>
 *     hover text; data-draw-tooltip="off" on the <svg> keeps the browser's instead.
 * Nothing is styled here: style .is-hover, .is-selected, .is-linked and .draw-tooltip in the
 * page's CSS (interactive.css has a start); the script only sets the tooltip's position.
 * No dependencies and no inline code, so it runs under a strict Content-Security-Policy.
 * Drawings added later (e.g. by htmx) are picked up on "htmx:load" (htmx 2) or
 * "htmx:after:process" (htmx 4), or call ictDraw.init(svg);
 * so is a part swapped into a drawing (draw.svg.to_svg_fragment), or call ictDraw.initAll(part).
 */
(function () {
  "use strict";

  function partData(el) {
    const data = {};
    for (const [key, value] of Object.entries(el.dataset)) {
      if (key !== "id" && key !== "kind") data[key] = value;
    }
    return { id: el.dataset.id, kind: el.dataset.kind || "", data };
  }

  function refs(id) {
    return document.querySelectorAll(`[data-draw-ref="${CSS.escape(id)}"]`);
  }

  function mark(svg, id, on) {
    svg.querySelectorAll(`[data-id="${CSS.escape(id)}"]`).forEach((el) => el.classList.toggle("is-hover", on));
    refs(id).forEach((el) => el.classList.toggle("is-linked", on));
  }

  function select(svg, part) {
    const current = svg.querySelector(".is-selected");
    if (!current && !part) return; // nothing to clear
    if (current) current.classList.remove("is-selected");
    if (current) current.setAttribute("aria-pressed", "false");
    const same = part && current === part;
    if (part && !same) {
      part.classList.add("is-selected");
      part.setAttribute("aria-pressed", "true");
    }
    svg.dispatchEvent(new CustomEvent("draw:select", {
      bubbles: true, detail: part && !same ? partData(part) : null,
    }));
  }

  const titles = new WeakMap();
  let tip = null;

  function words(key) {
    return key.replace(/[A-Z]/g, (m) => " " + m.toLowerCase()).replace(/_/g, " ");
  }

  function showTip(part, x, y) {
    if (!tip) {
      tip = document.createElement("div");
      tip.className = "draw-tooltip";
      tip.setAttribute("role", "tooltip");
      tip.hidden = true;
      document.body.appendChild(tip);
    }
    const title = titles.get(part) || "";
    const { data } = partData(part);
    const lines = Object.entries(data).map(([k, v]) => `${words(k)}: ${v}`);
    if (!title && !lines.length) return;
    tip.replaceChildren();
    if (title) {
      const head = document.createElement("strong");
      head.textContent = title;
      tip.appendChild(head);
    }
    for (const line of lines) {
      const row = document.createElement("div");
      row.textContent = line;
      tip.appendChild(row);
    }
    tip.hidden = false;
    const room = document.documentElement;
    const left = Math.min(x + 14, room.clientWidth - tip.offsetWidth - 4);
    const top = y + 18 + tip.offsetHeight > room.clientHeight ? y - tip.offsetHeight - 10 : y + 18;
    tip.style.left = `${Math.max(4, left)}px`;
    tip.style.top = `${Math.max(4, top)}px`;
  }

  function hideTip() {
    if (tip) tip.hidden = true;
  }

  // Shows what belongs at the scale on the screen now: data-scales is "<from> <to>", in units of the
  // drawing to a millimeter on paper. A little wider than asked, so ranges that meet leave no gap.
  function detail(svg) {
    const matrix = svg.getScreenCTM();
    if (!matrix || !matrix.a) return; // not on the screen
    const now = 96 / 25.4 / Math.hypot(matrix.a, matrix.b);
    svg.querySelectorAll("[data-scales]").forEach((el) => {
      const [from, to] = el.dataset.scales.split(" ").map(Number);
      el.style.display = now >= from * 0.98 && now <= to * 1.02 ? "" : "none";
    });
  }

  function zoomable(svg) {
    const start = svg.getAttribute("viewBox").split(/[ ,]+/).map(Number);
    let view = start.slice();
    let drag = null;
    const apply = () => { svg.setAttribute("viewBox", view.join(" ")); detail(svg); };
    new ResizeObserver(() => detail(svg)).observe(svg); // also once now
    const point = (event) => {
      const box = svg.getBoundingClientRect();
      return [view[0] + ((event.clientX - box.left) / box.width) * view[2],
              view[1] + ((event.clientY - box.top) / box.height) * view[3]];
    };
    svg.addEventListener("wheel", (event) => {
      event.preventDefault();
      const [px, py] = point(event);
      const k = Math.exp(Math.sign(event.deltaY) * 0.15);
      const w = Math.min(start[2] * 4, Math.max(start[2] / 40, view[2] * k));
      const h = w * (view[3] / view[2]);
      view = [px - ((px - view[0]) * w) / view[2], py - ((py - view[1]) * h) / view[3], w, h];
      apply();
    }, { passive: false });
    svg.addEventListener("pointerdown", (event) => {
      if (event.target.closest("[data-id]")) return;
      drag = { x: event.clientX, y: event.clientY, view: view.slice() };
      svg.setPointerCapture(event.pointerId);
    });
    svg.addEventListener("pointermove", (event) => {
      if (!drag) return;
      const box = svg.getBoundingClientRect();
      view[0] = drag.view[0] - ((event.clientX - drag.x) / box.width) * view[2];
      view[1] = drag.view[1] - ((event.clientY - drag.y) / box.height) * view[3];
      apply();
    });
    svg.addEventListener("pointerup", () => { drag = null; });
    svg.addEventListener("dblclick", () => { view = start.slice(); apply(); });
  }

  function setup(svg, part) {
    part.setAttribute("tabindex", "0");
    part.setAttribute("role", "button");
    part.setAttribute("aria-pressed", "false");
    const title = part.querySelector(":scope > title");
    if (title) part.setAttribute("aria-label", title.textContent);
    if (title && svg.dataset.drawTooltip !== "off") {
      titles.set(part, title.textContent);
      title.remove(); // the tooltip shows it instead of the browser
    }
  }

  function init(svg) {
    if (svg.dataset.drawReady) return;
    svg.dataset.drawReady = "1";
    svg.setAttribute("role", "group");
    svg.querySelectorAll("[data-id]").forEach((part) => setup(svg, part));
    const tips = svg.dataset.drawTooltip !== "off";
    const partOf = (event) => event.target.closest && event.target.closest("[data-id]");
    svg.addEventListener("pointerover", (e) => { const p = partOf(e); if (p) mark(svg, p.dataset.id, true); });
    svg.addEventListener("pointerout", (e) => {
      const p = partOf(e);
      if (p) mark(svg, p.dataset.id, false);
      if (tips) hideTip();
    });
    svg.addEventListener("pointermove", (e) => {
      const p = partOf(e);
      if (tips && p) showTip(p, e.clientX, e.clientY);
    });
    svg.addEventListener("focusin", (e) => {
      const p = partOf(e);
      if (!p) return;
      mark(svg, p.dataset.id, true);
      if (tips) { const box = p.getBoundingClientRect(); showTip(p, box.left, box.bottom - 12); }
    });
    svg.addEventListener("focusout", (e) => {
      const p = partOf(e);
      if (p) mark(svg, p.dataset.id, false);
      if (tips) hideTip();
    });
    svg.addEventListener("click", (e) => select(svg, partOf(e) || null));
    svg.addEventListener("keydown", (e) => {
      const part = partOf(e);
      if (part && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); select(svg, part); }
      if (e.key === "Escape") select(svg, null);
    });
    if ("drawZoom" in svg.dataset) zoomable(svg);
  }

  // Hovering a linked element outside the drawing marks its part.
  document.addEventListener("pointerover", (e) => {
    const ref = e.target.closest && e.target.closest("[data-draw-ref]");
    if (!ref) return;
    document.querySelectorAll("svg[data-draw-interactive]").forEach((svg) => mark(svg, ref.dataset.drawRef, true));
  });
  document.addEventListener("pointerout", (e) => {
    const ref = e.target.closest && e.target.closest("[data-draw-ref]");
    if (!ref) return;
    document.querySelectorAll("svg[data-draw-interactive]").forEach((svg) => mark(svg, ref.dataset.drawRef, false));
  });

  function initAll(root) {
    root = root || document;
    // A part swapped into a drawing already set up (draw.svg.to_svg_fragment): set it up too.
    const host = root.closest && root.closest("svg[data-draw-interactive]");
    if (host && host.dataset.drawReady) {
      if (root.matches("[data-id]")) setup(host, root);
      root.querySelectorAll("[data-id]").forEach((part) => setup(host, part));
      if ("drawZoom" in host.dataset) detail(host);
      return;
    }
    root.querySelectorAll("svg[data-draw-interactive]").forEach(init);
  }

  window.ictDraw = { init, initAll, detail };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => initAll());
  else initAll();
  document.addEventListener("htmx:load", (e) => initAll(e.target)); // htmx 2
  document.addEventListener("htmx:after:process", (e) => initAll(e.target)); // htmx 4
})();
