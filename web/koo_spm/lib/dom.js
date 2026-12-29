// Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
// KoO StablePixel Multi Edit - building elements, and the icons (drawn for this product).

export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k in el && typeof v !== "string") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

// 24 x 24. Lines take the text colour; class "f" is a filled shape.
const turn = '<path d="M7.2 9.2A7 7 0 1 1 6 15.6"/><path class="f" d="M3 11.6 9.8 12 7 5z"/>';
const ICONS = {
  brush: '<path d="M20.5 3.5 12 12"/><circle class="f" cx="8" cy="16" r="4.6"/>',
  eraser: '<g transform="rotate(-38 12 10)"><rect x="4.5" y="6" width="15" height="8" rx="1.6"/><path class="f" d="M4.5 6h6v8h-6z"/></g><path d="M9 20.5h11.5"/>',
  rect: '<rect x="3.5" y="6" width="17" height="12" stroke-dasharray="3.4 2.6"/>',
  lasso: '<path stroke-dasharray="3.4 2.6" d="M4.5 13.5C1.5 7 9 3 14 5s8 4 6 8.5-8 2.5-10 5.5-4-1-5.5-5.500z"/>',
  hand: '<circle class="f" cx="12" cy="12" r="1.9"/><path class="f" d="M12 2l3.2 4.500H8.800zM12 22l3.2-4.500H8.800zM2 12l4.5-3.200v6.400zM22 12l-4.5-3.200v6.400z"/>',
  fit: '<path d="M3 4.500v15M21 4.500v15M9 12h6"/><path class="f" d="M5.5 12l4-3v6zM18.5 12l-4-3v6z"/>',
  undo: turn,
  redo: `<g transform="matrix(-1 0 0 1 24 0)">${turn}</g>`,
  eye: '<path d="M2.5 12Q12 2.5 21.5 12 12 21.5 2.5 12z"/><circle class="f" cx="12" cy="12" r="2.8"/>',
  eyeoff: '<path d="M2.5 9.500Q12 19 21.5 9.500M6.2 14l-1.7 3M12 15.800v3.400M17.8 14l1.7 3"/>',
  plus: '<path d="M12 5.500v13M5.5 12h13"/>',
  copy: '<rect class="f" x="3.5" y="9" width="11.5" height="11.5" rx="1.5"/><path d="M8.5 5V3.500h12v12H19"/>',
  trash: '<path d="M4 6.500h16M6 10l1.4 10.500h9.200L18 10zM10 3.500h4"/>',
  expand: '<rect x="3" y="4" width="18" height="16" rx="1.5"/><path class="f" d="M3 13h8v7H3z"/>',
  dice: '<rect x="5" y="5" width="14" height="14" rx="2.5" transform="rotate(14 12 12)"/><circle class="f" cx="8.8" cy="8" r="1.5"/><circle class="f" cx="12" cy="12" r="1.5"/><circle class="f" cx="15.2" cy="16" r="1.5"/>',
  image: '<rect x="3" y="5" width="18" height="14" rx="1.5"/><circle class="f" cx="16" cy="9.5" r="1.7"/><path class="f" d="M4 18l5.5-7.500L15 18z"/>',
  chevron: '<path class="f" d="M5.5 9h13L12 16.500z"/>',
};

export function icon(name, size) {
  return h("span", { class: "icon", html: `<svg viewBox="0 0 24 24" width="${size}" height="${size}" aria-hidden="true">${ICONS[name]}</svg>` });
}
