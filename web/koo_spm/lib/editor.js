// Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
// KoO StablePixel Multi Edit - the mask editor inside the node (and the same element enlarged to full screen).
// canvas.js paints; this file holds the edit list, the controls and what is saved with the workflow.
import { MaskCanvas, MaskLayer, makeCanvas, loadImage } from "./canvas.js";
import { h, icon } from "./dom.js";
import { MAX_EDITS, EXPAND, FEATHER, newEdit, newId, parseDoc, encodeMask, decodeMask, effectiveMask } from "./state.js";

class EditLayer extends MaskLayer {
  constructor(key, W, H, rle) { super(key, W, H); this.rle = rle; if (rle) this.load(); }
  load() {
    this.full = null;
    const c = super.ensureFull(), m = decodeMask(this.rle, this.W, this.H);
    if (m) { c.getContext("2d", { willReadFrequently: true }).putImageData(m.img, m.x, m.y); this.bbox = m.bbox; }
    this.updatePreview();
  }
  ensureFull() { if (!this.full && this.rle) this.load(); return super.ensureFull(); }
  commit() { this.rle = encodeMask(this.ensureFull(), this.bbox); if (!this.rle) this.bbox = null; this.halo = null; return this.rle; }
}

const TOOLS = [["brush", "brush", "Brush (B)"], ["eraser", "eraser", "Eraser (E, or hold Alt)"], ["rect", "rect", "Rectangle (R)"], ["lasso", "lasso", "Lasso (L)"], ["hand", "hand", "Move the view (H, or hold Space)"]];
const copy = (doc) => ({ ...doc, edits: doc.edits.map((e) => ({ ...e })) });

export class MaskEditor {
  // io: { read(), write(text), source() -> {url, key, wait}, wheel(event) }
  constructor(io) {
    this.io = io; this.layers = new Map(); this.sel = null; this.text = null; this.mismatch = false; this.original = false;
    this.root = h("div", { class: "kspm kspm-ed" });
    this.mount = h("div", { class: "kspm-mount" }, this.root);
    this._build();
    this.canvas = new MaskCanvas(this.view, {
      layer: (k) => (this.mismatch ? null : this.layer(k)), selectedKey: () => (this.mismatch || !this.canvas?.image ? null : this.sel),
      visibleLayers: () => (this.mismatch || this.original ? [] : this.doc.edits.filter((e) => e.visible).map((e) => e.id)),
      colorOf: (k) => this.edit(k)?.color || "#fff", labelOf: (k) => `${this.index(k) + 1}. ${this.edit(k)?.name || ""}`,
      halo: (k) => this.halo(k), restore: (d) => this.restore(d),
      wheelZooms: () => this.isLarge || document.activeElement === this.canvas.sink, onWheel: (e) => io.wheel(e),
      onMaskEdited: (k) => this.maskEdited(k),
    });
    this.root.addEventListener("keydown", (e) => this.key(e));
    this.root.addEventListener("keyup", (e) => { if (e.key === " ") this.canvas.spaceDown = false; });
    for (const t of ["pointerdown", "mousedown", "dblclick", "contextmenu"]) this.root.addEventListener(t, (e) => e.stopPropagation());
    this.setTool("brush");
    this.load();
    this.timer = setInterval(() => this.tick(), 400);
  }

  destroy() { clearInterval(this.timer); this.close(); this.canvas.destroy(); this.dead = true; }

  // ---------------------------------------------------------------- document
  edit(k) { return this.doc.edits.find((e) => e.id === k); }
  index(k) { return this.doc.edits.findIndex((e) => e.id === k); }
  get cur() { return this.edit(this.sel); }

  load() {        // from the node's saved value; called again after a workflow load or a graph undo
    const text = this.io.read() || "";
    if (text === this.text) return;
    this.text = text;
    this.doc = parseDoc(text);
    this.layers.clear(); this.canvas.resetHistory();
    if (!this.edit(this.sel)) this.sel = this.doc.edits[0].id;
    this.checkSize(); this.draw();
  }

  save() { this.text = JSON.stringify(this.doc); this.io.write(this.text); }

  change(fn) {    // one undoable operation on the edit list
    const before = copy(this.doc);
    if (fn() === false) return;
    this.canvas.pushDoc(before, copy(this.doc));
    this.save(); this.draw();
  }

  restore(doc) {
    this.doc = copy(doc);
    for (const [k, l] of this.layers) if ((this.edit(k)?.mask ?? null) !== l.rle) this.layers.delete(k);
    for (const l of this.layers.values()) l.halo = null;
    if (!this.edit(this.sel)) this.sel = this.doc.edits[Math.max(0, this.doc.edits.length - 1)].id;
    this.save(); this.draw();
  }

  layer(k) {
    const e = this.edit(k), { image, W, H } = this.canvas || {};
    if (!e || !image) return null;
    let l = this.layers.get(k);
    if (!l) {
      try { l = new EditLayer(k, W, H, e.mask); } catch (err) { console.warn("[KoO Multi Edit]", err); l = new EditLayer(k, W, H, ""); }
      this.layers.set(k, l);
    }
    return l;
  }

  halo(k) {
    const l = this.layer(k), e = this.edit(k);
    if (!l?.bbox) return null;
    if (!l.halo) { l.halo = effectiveMask(l.ensureFull(), l.W, l.H, e.expand, e.feather, e.color); if (k !== this.sel) l.full = null; }
    return l.halo;
  }

  maskEdited(k) {
    const e = this.edit(k);
    if (!e) return;
    e.mask = this.layer(k).commit(); e.visible = true;
    this.doc.w = this.canvas.W; this.doc.h = this.canvas.H;
    this.save(); this.drawChips(); this.drawState(); this.trim();
  }

  select(k) {
    this.sel = k; this.draw();
  }

  trim() {        // keep one full-resolution mask in memory; the others are rebuilt from their saved text when needed
    for (const [k, l] of this.layers) if (k !== this.sel && l.rle && l.full) l.full = null;
  }

  add(from = null) {
    if (this.doc.edits.length >= MAX_EDITS) return;
    this.change(() => {
      const e = newEdit(this.doc.edits);
      if (from) Object.assign(e, from, { id: newId(), color: e.color, name: `${from.name} copy`.slice(0, 80) });
      this.doc.edits.splice(from ? this.index(from.id) + 1 : this.doc.edits.length, 0, e);
      this.sel = e.id;
    });
  }

  remove() {
    this.change(() => {
      const i = this.index(this.sel);
      this.doc.edits.splice(i, 1);
      if (!this.doc.edits.length) this.doc.edits.push(newEdit([]));
      this.sel = this.doc.edits[Math.min(i, this.doc.edits.length - 1)].id;
    });
  }

  move(d, k = this.sel, to = null) {
    const i = this.index(k), j = to ?? i + d;
    if (i < 0 || j < 0 || j >= this.doc.edits.length || i === j) return;
    this.change(() => { this.doc.edits.splice(j, 0, this.doc.edits.splice(i, 1)[0]); });
  }

  // ---------------------------------------------------------------- source image
  tick() {
    if (!this.root.isConnected) return;
    if (Math.abs(this.canvas.ratio() - this.canvas.graphScale) > 0.05) this.canvas.resize();
    const s = this.io.source();
    if (s.key === this.srcKey) return;
    this.srcKey = s.key;
    if (!s.url) { this.canvas.image = null; this.empty.textContent = s.wait; this.empty.hidden = false; this.canvas.invalidate(); this.drawState(); return; }
    this.empty.textContent = "Loading image ..."; this.empty.hidden = !!this.canvas.image;
    loadImage(s.url).then((img) => {
      if (this.srcKey !== s.key || this.dead) return;
      const W = img.naturalWidth, H = img.naturalHeight;
      if (W !== this.canvas.W || H !== this.canvas.H) { this.layers.clear(); this.canvas.resetHistory(); }
      this.canvas.setImage(img, W, H);
      this.empty.hidden = true;
      this.checkSize(); this.draw();
    }).catch(() => { if (this.srcKey === s.key) { this.canvas.image = null; this.empty.textContent = "The image could not be loaded"; this.empty.hidden = false; this.drawState(); } });
  }

  checkSize() {
    const { image, W, H } = this.canvas || {};
    const painted = this.doc.edits.some((e) => e.mask);
    this.mismatch = !!(image && painted && (this.doc.w !== W || this.doc.h !== H));
    if (image && !painted && (this.doc.w !== W || this.doc.h !== H)) { this.doc.w = W; this.doc.h = H; }
    this.banner.hidden = !this.mismatch;
    if (this.mismatch) this.bannerText.textContent = `These masks were painted on a ${this.doc.w} × ${this.doc.h} image. The connected image is ${W} × ${H}.`;
  }

  fitMasks(clear) {
    const { W, H } = this.canvas, { w, h: hh } = this.doc, k = (W / w + H / hh) / 2;
    for (const e of this.doc.edits) {
      if (e.mask && !clear) {
        const old = new EditLayer(e.id, w, hh, e.mask), c = makeCanvas(W, H);
        c.getContext("2d", { willReadFrequently: true }).drawImage(old.full, 0, 0, W, H);
        e.mask = encodeMask(c, [0, 0, W, H]);
        e.expand = Math.round(Math.min(EXPAND[1], Math.max(EXPAND[0], e.expand * k))); e.feather = Math.round(Math.min(FEATHER[1], e.feather * k));
      } else e.mask = "";
    }
    this.doc.w = W; this.doc.h = H;
    this.layers.clear(); this.canvas.resetHistory();
    this.checkSize(); this.save(); this.draw();
  }

  // ---------------------------------------------------------------- interface
  button(ic, title, fn, label = "") {
    const b = h("button", { type: "button", class: `b${label ? " wide" : ""}`, title, "aria-label": title }, ic ? icon(ic, 15) : null, label ? h("span", {}, label) : null);
    b.addEventListener("mousedown", (e) => e.preventDefault());                    // keep the keyboard focus on the picture
    b.addEventListener("click", (e) => { e.stopPropagation(); fn(e); this.refocus(e); });
    return b;
  }

  refocus(e) { if (e.detail) this.canvas.focus(); }        // after a mouse click; keyboard users keep their place

  _build() {
    const b = this.button.bind(this);
    this.tools = Object.fromEntries(TOOLS.map(([t, ic, title]) => [t, b(ic, title, () => this.setTool(t))]));
    this.size = h("input", { type: "range", min: 0, max: 100, step: 1, title: "Brush size ([ and ])", "aria-label": "Brush size" });
    this.size.addEventListener("input", () => this.setSize(3 * Math.pow(400, this.size.value / 100), true));
    this.sizeText = h("span", { class: "num" });
    this.bUndo = b("undo", "Undo (Ctrl+Z)", () => this.canvas.undo()); this.bRedo = b("redo", "Redo (Ctrl+Shift+Z)", () => this.canvas.redo());
    this.bOrig = b("image", "Show the original image without masks (O)", () => this.setOriginal(!this.original));
    this.bLarge = b("expand", "Large editor (F)", () => this.toggleLarge());
    this.bar = h("div", { class: "ed-bar" }, Object.values(this.tools), h("div", { class: "size" }, this.size, this.sizeText), this.bUndo, this.bRedo,
      h("i", { class: "gap" }), this.bOrig, b("fit", "Fit the picture (0)", () => this.canvas.fit()), this.bLarge);
    this.empty = h("div", { class: "ed-empty" }, "Connect an image");
    this.bannerText = h("span", {});
    this.banner = h("div", { class: "ed-banner", hidden: true }, this.bannerText, b("", "Scale all masks to the connected image", () => this.fitMasks(false), "Fit masks to this image"), b("", "Remove all masks, keep the prompts", () => this.fitMasks(true), "Clear masks"));
    this.view = h("div", { class: "ed-view" }, this.empty, this.banner);
    this.chips = h("div", { class: "ed-chips", role: "tablist", "aria-label": "Edits" });
    this.name = h("input", { type: "text", class: "name", maxlength: 80, "aria-label": "Name of this edit" });
    this.name.addEventListener("change", () => { this.cur.name = this.name.value.trim() || `Edit ${this.index(this.sel) + 1}`; this.save(); this.draw(); });
    this.on = h("input", { type: "checkbox", class: "sw", title: "Run this edit", "aria-label": "Run this edit" });
    this.on.addEventListener("change", () => this.change(() => { this.cur.enabled = this.on.checked; }));
    this.bEye = b("eye", "Show or hide this mask", () => { this.cur.visible = !this.cur.visible; this.save(); this.draw(); });
    this.bUp = b("chevron", "Move earlier", () => this.move(-1)); this.bDown = b("chevron", "Move later", () => this.move(1));
    this.bUp.classList.add("left"); this.bDown.classList.add("right");
    this.bCopy = b("copy", "Duplicate this edit", () => this.add(this.cur));
    this.prompt = h("textarea", { rows: 3, placeholder: "What should change here? For example: Paint the door dark red.", "aria-label": "Prompt of this edit", spellcheck: "false" });
    this.prompt.addEventListener("input", () => { this.cur.prompt = this.prompt.value; this.save(); this.drawState(); this.markChip(); });
    this.expand = this.slider("Expand", "Grow (+) or shrink (-) the painted mask, in pixels", "expand", [-64, 128], EXPAND);
    this.feather = this.slider("Feather", "Width of the soft edge, in pixels. It lies inside the mask, never outside", "feather", [0, 128], FEATHER);
    this.vary = b("dice", "Try a different result for this edit only", () => this.change(() => { this.cur.variation += 1; }), "New variation");
    this.bClear = b("trash", "Erase this mask", () => this.change(() => { if (!this.cur.mask) return false; this.cur.mask = ""; this.layers.delete(this.sel); }), "Clear mask");
    this.hint = h("div", { class: "ed-hint", role: "status" });
    this.root.append(this.bar, this.view, h("div", { class: "ed-side" }, this.chips,
      h("div", { class: "ed-row" }, this.on, this.name, this.bEye, this.bUp, this.bDown, this.bCopy, b("trash", "Delete this edit", () => this.remove())),
      this.prompt, h("div", { class: "ed-row two" }, this.expand.el, this.feather.el), h("div", { class: "ed-row" }, this.vary, this.bClear, this.hint)));
  }

  slider(label, title, key, [lo, hi], [min, max]) {
    const r = h("input", { type: "range", min: lo, max: hi, step: 1, "aria-label": label }), n = h("input", { type: "number", min, max, step: 1, "aria-label": `${label} in pixels` });
    let before = null;
    const live = (v) => {
      v = Math.round(Math.min(max, Math.max(min, Number(v) || 0)));
      before ??= copy(this.doc);
      this.cur[key] = v; r.value = v; if (document.activeElement !== n) n.value = v;
      const l = this.layers.get(this.sel); if (l) l.halo = null;
      this.canvas.invalidate();
    };
    const done = () => { if (before) { this.canvas.pushDoc(before, copy(this.doc)); before = null; this.save(); this.draw(); } };
    r.addEventListener("input", () => live(r.value)); r.addEventListener("change", done);
    n.addEventListener("change", () => { live(n.value); n.value = this.cur[key]; done(); });
    return { el: h("label", { class: "sl", title }, h("span", {}, label), r, n), set: (v) => { r.value = v; n.value = v; } };
  }

  setTool(t) { this.canvas.tool = t; for (const [k, b] of Object.entries(this.tools)) b.classList.toggle("on", k === t); this.canvas.canvas.style.cursor = t === "hand" ? "grab" : t === "brush" || t === "eraser" ? "none" : "crosshair"; this.setSize(this.canvas.brushSize); this.canvas.invalidate(); }
  setSize(v, fromSlider) { v = Math.min(1200, Math.max(3, v)); this.canvas.brushSize = v; if (!fromSlider) this.size.value = 100 * Math.log(v / 3) / Math.log(400); this.sizeText.textContent = `${Math.round(v)} px`; this.canvas.invalidate(); }
  setOriginal(v) { this.original = v; this.bOrig.classList.toggle("on", v); this.canvas.invalidate(); }
  say(t) { this.hint.textContent = t; }

  draw() { this.trim();
    const e = this.cur, i = this.index(this.sel);
    this.root.style.setProperty("--c", e.color);
    this.name.value = e.name; this.on.checked = e.enabled;
    if (this.prompt.value !== e.prompt) this.prompt.value = e.prompt;
    this.expand.set(e.expand); this.feather.set(e.feather);
    this.bEye.replaceChildren(icon(e.visible ? "eye" : "eyeoff", 15)); this.bEye.classList.toggle("dim", !e.visible);
    this.bUp.disabled = i === 0; this.bDown.disabled = i === this.doc.edits.length - 1;
    this.bCopy.disabled = this.doc.edits.length >= MAX_EDITS;
    this.vary.lastChild.textContent = e.variation ? `New variation (${e.variation})` : "New variation";
    this.drawChips(); this.drawState(); this.canvas.invalidate();
  }

  drawChips() {
    this.chips.replaceChildren(...this.doc.edits.map((e, i) => {
      const c = h("button", { type: "button", role: "tab", class: "chip", draggable: "true", "data-id": e.id, "aria-selected": e.id === this.sel ? "true" : "false" }, h("i", {}), h("b", {}, i + 1), h("span", {}, e.name));
      c.style.setProperty("--k", e.color);
      c.addEventListener("click", (ev) => { ev.stopPropagation(); this.select(e.id); this.refocus(ev); });
      c.addEventListener("dragstart", (ev) => { ev.stopPropagation(); this.drag = e.id; ev.dataTransfer.setData("text/plain", e.name); ev.dataTransfer.effectAllowed = "move"; });
      c.addEventListener("dragover", (ev) => { if (this.drag) { ev.preventDefault(); ev.stopPropagation(); } });
      c.addEventListener("drop", (ev) => { ev.preventDefault(); ev.stopPropagation(); const k = this.drag; this.drag = null; if (k) this.move(0, k, i); });
      c.addEventListener("dragend", () => { this.drag = null; });
      return c;
    }), ...(this.doc.edits.length < MAX_EDITS ? [this.button("plus", "Add another edit", () => this.add(), "Add edit")] : []));
    this.markChip();
  }

  markChip() {
    for (const c of this.chips.querySelectorAll(".chip")) {
      const e = this.edit(c.dataset.id);
      c.classList.toggle("on", e.id === this.sel); c.classList.toggle("off", !e.enabled); c.classList.toggle("todo", e.enabled && (!e.mask || !e.prompt.trim())); c.classList.toggle("hid", !e.visible);
      c.title = `${e.name}${!e.enabled ? " (off)" : !e.mask ? " (no mask yet)" : !e.prompt.trim() ? " (no prompt yet)" : ""}`;
    }
  }

  drawState() {
    const e = this.cur;
    this.bUndo.disabled = !this.canvas?.undoStack.length; this.bRedo.disabled = !this.canvas?.redoStack.length;
    this.bClear.disabled = !e.mask;
    this.say(this.mismatch ? "" : !this.canvas?.image ? "" : !e.mask ? "Paint the area to change" : !e.prompt.trim() ? "Write a prompt" : !e.enabled ? "This edit is off" : "");
  }

  key(e) {
    const text = e.target.tagName === "TEXTAREA" || (e.target.tagName === "INPUT" && ["text", "number"].includes(e.target.type) && e.target !== this.canvas.sink);
    if (e.key === "Escape") { if (this.canvas.action) this.canvas.cancelInteraction(); else if (this.isLarge) this.close(); else return; e.preventDefault(); e.stopPropagation(); return; }
    if (e.ctrlKey && e.key === "Enter") return;                                         // ComfyUI: queue
    if (text) { e.stopPropagation(); return; }
    const k = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey;
    if (mod && k === "z") e.shiftKey ? this.canvas.redo() : this.canvas.undo();
    else if (mod && k === "y") this.canvas.redo();
    else if (mod) return;
    else if (k === " ") this.canvas.spaceDown = true;
    else if (k === "[") this.setSize(this.canvas.brushSize / 1.15); else if (k === "]") this.setSize(this.canvas.brushSize * 1.15);
    else if (k === "b") this.setTool("brush"); else if (k === "e") this.setTool("eraser"); else if (k === "r") this.setTool("rect"); else if (k === "l") this.setTool("lasso"); else if (k === "h") this.setTool("hand");
    else if (k === "o") this.setOriginal(!this.original); else if (k === "0") this.canvas.fit(); else if (k === "f") this.toggleLarge();
    else if (/^[1-9]$/.test(k)) { const x = this.doc.edits[k - 1]; if (x) this.select(x.id); }
    else if (e.target.type === "range" || e.target.type === "checkbox" || e.target.tagName === "BUTTON") return;
    e.preventDefault(); e.stopPropagation();
  }

  toggleLarge() { this.isLarge ? this.close() : this.openLarge(); }
  openLarge() {
    this.isLarge = true;
    this.over = h("div", { class: "kspm-large", role: "dialog", "aria-label": "KoO Multi Edit Mask Editor" }, this.root);
    document.body.appendChild(this.over);
    this.bLarge.title = "Back to the node (Esc)"; this.bLarge.classList.add("on");
    this.canvas.fitted = true; this.canvas.resize(); this.canvas.focus();
  }
  close() {
    if (!this.isLarge) return;
    this.isLarge = false;
    this.mount.appendChild(this.root); this.over.remove(); this.over = null;
    this.bLarge.title = "Large editor (F)"; this.bLarge.classList.remove("on");
    this.canvas.fitted = true; this.canvas.resize();
  }
}
