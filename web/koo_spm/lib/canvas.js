// Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
// KoO StablePixel Multi Edit - the picture with its masks: view, brush, eraser, rectangle, lasso, undo.
//
// A mask is a canvas as large as the picture (white, alpha = mask). Zoom, position and screen scaling only affect
// drawing on the screen, never the mask.
import { h } from "./dom.js";

const UNDO_BYTES = 512 * 1024 * 1024;
const limit = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const context = (c) => c.getContext("2d", { willReadFrequently: true });

export function makeCanvas(w, h) {
  const c = document.createElement("canvas");
  c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h));
  return c;
}

export function loadImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`could not load ${url}`));
    img.src = url;
  });
}

export class MaskLayer {
  constructor(key, W, H) { this.key = key; this.W = W; this.H = H; this.full = null; this.preview = null; this.bbox = null; }

  ensureFull() {
    if (!this.full) { this.full = makeCanvas(this.W, this.H); this.bbox = null; }
    return this.full;
  }

  updatePreview() {       // small copy for the masks that are shown but not selected
    const s = Math.min(1, 1024 / Math.max(this.W, this.H));
    this.preview = makeCanvas(this.W * s, this.H * s);
    this.preview.getContext("2d").drawImage(this.full, 0, 0, this.preview.width, this.preview.height);
  }

  computeBBox() {         // [x0, y0, x1, y1], exclusive, of everything at least half covered
    const { width: W, height: H } = this.full, d = context(this.full).getImageData(0, 0, W, H).data;
    let x0 = W, y0 = H, x1 = 0, y1 = 0;
    for (let y = 0, i = 3; y < H; y++) for (let x = 0; x < W; x++, i += 4) {
      if (d[i] < 128) continue;
      if (x < x0) x0 = x;
      if (x >= x1) x1 = x + 1;
      if (y < y0) y0 = y;
      y1 = y + 1;
    }
    this.bbox = y1 ? [x0, y0, x1, y1] : null;
  }
}

export class MaskCanvas {
  // cb: { layer(key), selectedKey(), visibleLayers(), colorOf(key), labelOf(key), halo(key), onMaskEdited(key), restore(doc), wheelZooms(), onWheel(event) }
  constructor(host, cb) {
    this.host = host; this.cb = cb;
    this.canvas = h("canvas", {});
    // Focus lives on a read-only input: ComfyUI then leaves Ctrl+Z, Delete and letter keys to the editor.
    this.sink = h("input", { class: "ed-sink", readonly: true, tabindex: "-1", "aria-label": "Mask canvas" });
    host.append(this.canvas, this.sink);
    this.tint = makeCanvas(8, 8);
    this.image = null; this.W = 1; this.H = 1;
    this.scale = 1; this.ox = 0; this.oy = 0;
    this.tool = "brush"; this.brushSize = 80;
    this.pointer = null; this.action = null; this.spaceDown = false;
    this.resetHistory();
    this._bind();
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(host);
    this.resize();
    const loop = () => {
      if (this.destroyed) return;
      if (this.needsRender) { this.needsRender = false; this.render(); }
      requestAnimationFrame(loop);
    };
    requestAnimationFrame(loop);
  }

  destroy() { this.destroyed = true; this.resizeObserver.disconnect(); this.canvas.remove(); this.sink.remove(); }
  invalidate() { this.needsRender = true; }
  focus() { this.sink.focus({ preventScroll: true }); }
  setImage(img, W, H) { this.image = img; this.W = W; this.H = H; this.before = null; this.fit(); }

  // ---------------------------------------------------------------- view
  ratio() { return (this.host.getBoundingClientRect().width / (this.host.clientWidth || 1)) || 1; }

  resize() {
    this.cssW = Math.max(1, this.host.clientWidth); this.cssH = Math.max(1, this.host.clientHeight);
    this.graphScale = this.ratio();
    this.dpr = (window.devicePixelRatio || 1) * limit(this.graphScale, 1, 3);   // stay sharp when the graph is zoomed in
    for (const c of [this.canvas, this.tint]) { c.width = Math.round(this.cssW * this.dpr); c.height = Math.round(this.cssH * this.dpr); }
    this.canvas.style.width = `${this.cssW}px`; this.canvas.style.height = `${this.cssH}px`;
    if (this.image && this.fitted !== false) this.fit();
    this.invalidate();
  }

  fit() {
    this.scale = Math.min(this.cssW / this.W, this.cssH / this.H) * 0.94;
    this.ox = (this.cssW - this.W * this.scale) / 2; this.oy = (this.cssH - this.H * this.scale) / 2;
    this.fitted = true;
    this.invalidate();
  }

  zoomAt(sx, sy, factor) {
    const s = limit(this.scale * factor, 0.01, 64), k = s / this.scale;
    this.ox = sx - (sx - this.ox) * k; this.oy = sy - (sy - this.oy) * k;
    this.scale = s; this.fitted = false;
    this.invalidate();
  }

  // ---------------------------------------------------------------- pointer
  _bind() {
    const c = this.canvas, on = (t, f, o) => c.addEventListener(t, f, o);
    on("mousedown", (e) => e.preventDefault());     // or the browser would move the focus
    on("contextmenu", (e) => { e.preventDefault(); e.stopPropagation(); });
    on("wheel", (e) => {
      if (!this.cb.wheelZooms()) return this.cb.onWheel(e);
      e.preventDefault(); e.stopPropagation();
      const p = this._point(e);
      this.zoomAt(p.sx, p.sy, Math.pow(1.0018, -e.deltaY));
    }, { passive: false });
    on("pointerdown", (e) => { e.stopPropagation(); this._down(e); });
    on("pointermove", (e) => { if (e.buttons) e.stopPropagation(); this._move(e); });
    on("pointerup", (e) => this._up(e));
    on("pointercancel", (e) => this._up(e));
    on("pointerleave", () => { this.pointer = null; this.invalidate(); });
  }

  _point(e) {             // sx, sy: inside the view; x, y: in the picture
    const r = this.canvas.getBoundingClientRect(), k = r.width / this.cssW || 1;
    const sx = (e.clientX - r.left) / k, sy = (e.clientY - r.top) / k;
    return { sx, sy, x: (sx - this.ox) / this.scale, y: (sy - this.oy) / this.scale };
  }

  _down(e) {
    const p = this._point(e);
    this.focus();
    this.canvas.setPointerCapture(e.pointerId);
    if (e.button === 1 || this.spaceDown || this.tool === "hand") { this.action = { type: "pan", dx: this.ox - p.sx, dy: this.oy - p.sy }; return; }
    const key = this.cb.selectedKey(), layer = key && this.cb.layer(key);
    if (e.button !== 0 || !layer) return;
    const a = this.action = { type: this.tool === "eraser" ? "brush" : this.tool, layer, erase: e.altKey || this.tool === "eraser", points: [[p.x, p.y]] };
    if (a.type === "brush") { this._begin(layer); this._stroke(a, p.x, p.y); }
    this.invalidate();
  }

  _move(e) {
    const p = this.pointer = this._point(e), a = this.action;
    this.invalidate();
    if (!a) return;
    if (a.type === "pan") { this.ox = p.sx + a.dx; this.oy = p.sy + a.dy; this.fitted = false; return; }
    if (a.type === "brush") { this._stroke(a, p.x, p.y); return; }
    if (a.type === "lasso") {
      const [x, y] = a.points[a.points.length - 1];
      if (Math.hypot(x - p.x, y - p.y) * this.scale > 2) a.points.push([p.x, p.y]);
      return;
    }
    const [x, y] = a.points[0];
    let dx = p.x - x, dy = p.y - y;
    if (e.shiftKey) { const s = Math.max(Math.abs(dx), Math.abs(dy)); dx = dx < 0 ? -s : s; dy = dy < 0 ? -s : s; }   // square
    a.points[1] = [x + dx, y + dy];
  }

  _up(e) {
    const a = this.action;
    this.action = null;
    if (this.canvas.hasPointerCapture(e.pointerId)) this.canvas.releasePointerCapture(e.pointerId);
    this.invalidate();
    if (!a || a.type === "pan") return;
    if (a.type === "brush") return this._finish(a.layer, a.area, a.erase);
    let pts = a.points;
    if (a.type === "rect") {
      if (pts.length < 2) return;
      const [[ax, ay], [bx, by]] = pts.map((q) => q.map(Math.round));
      if (ax === bx || ay === by) return;
      pts = [[ax, ay], [bx, ay], [bx, by], [ax, by]];
    } else if (pts.length < 3) return;
    this._begin(a.layer);
    this._paint(a.layer, a.erase, (c) => { this._path(c, pts); c.fill(); });
    const xs = pts.map((q) => q[0]), ys = pts.map((q) => q[1]);
    this._finish(a.layer, [Math.min(...xs) - 2, Math.min(...ys) - 2, Math.max(...xs) + 2, Math.max(...ys) + 2], a.erase);
  }

  cancelInteraction() {   // Escape: a stroke is taken back, an unfinished shape is dropped
    const a = this.action;
    this.action = null;
    if (a?.type === "brush") { const c = context(a.layer.full); c.clearRect(0, 0, a.layer.W, a.layer.H); c.drawImage(this.before, 0, 0); }
    this.invalidate();
  }

  // ---------------------------------------------------------------- painting
  _paint(layer, erase, draw) {
    const c = context(layer.ensureFull());
    c.save();
    c.globalCompositeOperation = erase ? "destination-out" : "source-over";
    c.fillStyle = c.strokeStyle = "#fff";
    draw(c);
    c.restore();
  }

  _path(c, pts) { c.beginPath(); pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); c.closePath(); }

  _stroke(a, x, y) {      // from the last point to x, y, as one thick line with round ends
    const [px, py] = a.last || [x, y], r = Math.max(0.5, this.brushSize / 2);
    this._paint(a.layer, a.erase, (c) => {
      c.lineWidth = 2 * r; c.lineCap = "round";
      c.beginPath(); c.arc(x, y, r, 0, 2 * Math.PI); c.fill();
      c.beginPath(); c.moveTo(px, py); c.lineTo(x, y); c.stroke();
    });
    a.last = [x, y];
    const b = a.area || [x, y, x, y], m = r + 2;
    a.area = [Math.min(b[0], x - m), Math.min(b[1], y - m), Math.max(b[2], x + m), Math.max(b[3], y + m)];
  }

  // ---------------------------------------------------------------- undo: painting and operations on the edit list
  resetHistory() { this.undoStack = []; this.redoStack = []; }

  _begin(layer) {         // remember the mask before the change
    const full = layer.ensureFull();
    if (this.before?.width !== full.width || this.before?.height !== full.height) this.before = makeCanvas(full.width, full.height);
    const c = context(this.before);
    c.clearRect(0, 0, full.width, full.height);
    c.drawImage(full, 0, 0);
  }

  _finish(layer, area, erased) {
    const x0 = Math.max(0, Math.floor(area[0])), y0 = Math.max(0, Math.floor(area[1]));
    const x1 = Math.min(layer.W, Math.ceil(area[2])), y1 = Math.min(layer.H, Math.ceil(area[3]));
    if (x1 > x0 && y1 > y0) {
      const part = (c) => context(c).getImageData(x0, y0, x1 - x0, y1 - y0);
      this._remember({ key: layer.key, x: x0, y: y0, before: part(this.before), after: part(layer.full) });
      const b = layer.bbox;       // painting can only enlarge the box; the exact one follows from the saved mask
      if (!erased) layer.bbox = b ? [Math.min(b[0], x0), Math.min(b[1], y0), Math.max(b[2], x1), Math.max(b[3], y1)] : [x0, y0, x1, y1];
    }
    if (erased) layer.computeBBox();
    layer.updatePreview();
    this.cb.onMaskEdited(layer.key);
  }

  pushDoc(before, after) { this._remember({ doc: true, before, after }); }

  _remember(step) {
    this.redoStack = [];
    this.undoStack.push(step);
    const size = (s) => (s.doc ? 0 : 2 * s.before.data.length);
    let total = this.undoStack.reduce((n, s) => n + size(s), 0);
    while (total > UNDO_BYTES && this.undoStack.length > 1) total -= size(this.undoStack.shift());
  }

  undo() { this._step(this.undoStack, this.redoStack, "before"); }
  redo() { this._step(this.redoStack, this.undoStack, "after"); }

  _step(from, to, side) {
    const s = from[from.length - 1], layer = s && !s.doc ? this.cb.layer(s.key) : null;
    if (!s || (!s.doc && !layer)) return;
    to.push(from.pop());
    if (s.doc) this.cb.restore(s[side]);
    else {
      context(layer.ensureFull()).putImageData(s[side], s.x, s.y);
      layer.computeBBox(); layer.updatePreview();
      this.cb.onMaskEdited(s.key);
    }
    this.invalidate();
  }

  // ---------------------------------------------------------------- drawing
  render() {
    const c = this.canvas.getContext("2d"), k = this.dpr, keys = this.cb.visibleLayers(), sel = this.cb.selectedKey();
    const inPicture = (g) => g.setTransform(k * this.scale, 0, 0, k * this.scale, k * this.ox, k * this.oy);
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, this.canvas.width, this.canvas.height);
    if (!this.image) return;
    inPicture(c);
    c.imageSmoothingEnabled = this.scale * k < 2;       // show single pixels when zoomed in
    c.drawImage(this.image, 0, 0, this.W, this.H);
    c.imageSmoothingEnabled = true;
    if (this.action?.type !== "brush") {                // the soft, expanded area an edit will really change
      c.globalAlpha = 0.34;
      for (const key of keys) { const halo = this.cb.halo(key); if (halo) c.drawImage(halo, 0, 0, this.W, this.H); }
    }
    c.setTransform(1, 0, 0, 1, 0, 0);
    const t = this.tint.getContext("2d");
    for (const key of keys) {                           // painted masks in their colours
      const layer = this.cb.layer(key), mask = key === sel ? layer?.full : layer?.preview || layer?.full;
      if (!mask) continue;
      t.setTransform(1, 0, 0, 1, 0, 0); t.globalCompositeOperation = "copy";
      inPicture(t); t.drawImage(mask, 0, 0, this.W, this.H);
      t.setTransform(1, 0, 0, 1, 0, 0); t.globalCompositeOperation = "source-in";
      t.fillStyle = this.cb.colorOf(key); t.fillRect(0, 0, this.tint.width, this.tint.height);
      c.globalAlpha = key === sel ? 0.55 : 0.36;
      c.drawImage(this.tint, 0, 0);
    }
    c.globalAlpha = 1;
    c.setTransform(k, 0, 0, k, 0, 0);
    this._labels(c, keys, sel);
    this._toolPreview(c);
  }

  _labels(c, keys, sel) {
    c.font = "600 12px system-ui, sans-serif";
    for (const key of keys) {
      const b = this.cb.layer(key)?.bbox;
      if (!b) continue;
      const text = this.cb.labelOf(key), x = this.ox + b[0] * this.scale, y = this.oy + b[1] * this.scale;
      c.globalAlpha = key === sel ? 1 : 0.85;
      c.fillStyle = this.cb.colorOf(key); c.fillRect(x, y - 19, c.measureText(text).width + 12, 18);
      c.globalAlpha = 1;
      c.fillStyle = "#111"; c.fillText(text, x + 6, y - 6);
    }
  }

  _toolPreview(c) {
    const a = this.action, screen = ([x, y]) => [this.ox + x * this.scale, this.oy + y * this.scale];
    const outline = (draw) => { for (const [color, width] of [["rgba(0,0,0,.8)", 3], ["#fff", 1.2]]) { c.strokeStyle = color; c.lineWidth = width; draw(); c.stroke(); } };
    if (a?.type === "lasso") outline(() => this._path(c, a.points.map(screen)));
    if (a?.type === "rect" && a.points[1]) {
      const [[ax, ay], [bx, by]] = a.points, p = screen([Math.max(ax, bx), Math.max(ay, by)]);
      outline(() => this._path(c, [[ax, ay], [bx, ay], [bx, by], [ax, by]].map(screen)));
      const text = `${Math.round(Math.abs(bx - ax))} × ${Math.round(Math.abs(by - ay))} px`;
      c.font = "600 11px system-ui, sans-serif";
      c.fillStyle = "rgba(0,0,0,.7)"; c.fillRect(p[0] + 6, p[1] + 6, c.measureText(text).width + 10, 18);
      c.fillStyle = "#fff"; c.fillText(text, p[0] + 11, p[1] + 19);
    }
    if (this.pointer && !this.spaceDown && ["brush", "eraser"].includes(this.tool)) outline(() => { c.beginPath(); c.arc(this.pointer.sx, this.pointer.sy, this.brushSize / 2 * this.scale, 0, 2 * Math.PI); });
  }
}
