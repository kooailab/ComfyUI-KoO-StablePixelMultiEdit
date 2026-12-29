// Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
// KoO StablePixel Multi Edit - the editor document and its mask codec (mirror of koo_spm/state.py).
// Masks are binary run lengths at full image resolution, stored inside the workflow.
import { makeCanvas } from "./canvas.js";

export const MAX_EDITS = 10;
export const COLORS = ["#F472B6", "#38BDF8", "#A3E635", "#FBBF24", "#C084FC", "#34D399", "#FB7185", "#60A5FA", "#F97316", "#2DD4BF"];
export const EXPAND = [-256, 512], FEATHER = [0, 512];

export function newEdit(edits) {
  const used = new Set(edits.map((e) => e.color)), names = new Set(edits.map((e) => e.name));
  let n = edits.length + 1;
  while (names.has(`Edit ${n}`)) n++;
  return { id: newId(), name: `Edit ${n}`, prompt: "", enabled: true, visible: true, expand: 16, feather: 16, variation: 0,
           color: COLORS.find((c) => !used.has(c)) || COLORS[edits.length % COLORS.length], mask: "" };
}

export function newId() { return `e${Array.from(crypto.getRandomValues(new Uint8Array(5)), (b) => b.toString(16).padStart(2, "0")).join("")}`; }

const num = (v, d, [lo, hi]) => { v = Math.round(Number(v)); return Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : d; };

export function parseDoc(text) {
  let d = null;
  try { d = text ? JSON.parse(text) : null; } catch (_) { /* damaged: Python reports it, the editor starts clean */ }
  const doc = { v: 1, w: Number(d?.w) || 0, h: Number(d?.h) || 0, edits: [] };
  for (const e of (Array.isArray(d?.edits) ? d.edits : []).slice(0, MAX_EDITS)) {
    if (!e || typeof e !== "object") continue;
    const base = newEdit(doc.edits);
    doc.edits.push({ id: doc.edits.some((x) => x.id === e.id) || !e.id ? base.id : String(e.id), name: String(e.name || base.name), prompt: String(e.prompt || ""),
      enabled: e.enabled !== false, visible: e.visible !== false, expand: num(e.expand ?? 16, 16, EXPAND), feather: num(e.feather ?? 16, 16, FEATHER),
      variation: num(e.variation ?? 0, 0, [0, 2 ** 31]), color: /^#[0-9a-f]{6}$/i.test(e.color) ? e.color : base.color, mask: typeof e.mask === "string" ? e.mask : "" });
  }
  if (!doc.edits.length) doc.edits.push(newEdit([]));
  return doc;
}

export function encodeMask(canvas, bbox) {
  if (!canvas || !bbox) return "";
  const W = canvas.width, H = canvas.height;
  const x0 = Math.max(0, Math.floor(bbox[0])), y0 = Math.max(0, Math.floor(bbox[1])), x1 = Math.min(W, Math.ceil(bbox[2])), y1 = Math.min(H, Math.ceil(bbox[3]));
  const bw = x1 - x0, bh = y1 - y0;
  if (bw <= 0 || bh <= 0) return "";
  const d = canvas.getContext("2d", { willReadFrequently: true }).getImageData(x0, y0, bw, bh).data;
  const out = [];
  let cur = 0, run = 0, any = false;
  const flush = () => { let r = run; while (r > 127) { out.push((r % 128) | 128); r = Math.floor(r / 128); } out.push(r); };
  const add = (v, n) => { if (!n) return; if (v === cur) run += n; else { flush(); cur = v; run = n; } };
  add(0, y0 * W + x0);
  for (let y = 0; y < bh; y++) {
    if (y) add(0, W - bw);
    let i = y * bw * 4 + 3;
    for (let x = 0; x < bw;) {
      const v = d[i] >= 128 ? 1 : 0;
      let k = x + 1; i += 4;
      while (k < bw && (d[i] >= 128 ? 1 : 0) === v) { k++; i += 4; }
      if (v) any = true;
      add(v, k - x); x = k;
    }
  }
  add(0, (H - y1) * W + (W - x1));
  flush();
  if (!any) return "";
  let s = "";
  for (let i = 0; i < out.length; i += 8192) s += String.fromCharCode.apply(null, out.slice(i, i + 8192));
  return btoa(s);
}

// -> { canvas-ready ImageData, x, y, bbox } or null (empty); throws when the mask does not fit W x H
export function decodeMask(text, W, H) {
  if (!text) return null;
  const bin = atob(text), runs = [];
  let v = 0, m = 1, total = 0;
  for (let i = 0; i < bin.length; i++) {
    const b = bin.charCodeAt(i);
    v += (b & 127) * m;
    if (b & 128) m *= 128; else { runs.push(v); total += v; v = 0; m = 1; }
  }
  if (total !== W * H) throw new Error("the mask belongs to an image of another size");
  let x0 = W, y0 = H, x1 = 0, y1 = 0;
  for (let i = 0, p = 0; i < runs.length; p += runs[i++]) {
    if (!(i & 1) || !runs[i]) continue;
    const a = p, b = p + runs[i] - 1, ya = Math.floor(a / W), yb = Math.floor(b / W);
    y0 = Math.min(y0, ya); y1 = Math.max(y1, yb + 1);
    if (yb > ya) { x0 = 0; x1 = W; } else { x0 = Math.min(x0, a % W); x1 = Math.max(x1, (b % W) + 1); }
  }
  if (y1 <= y0) return null;
  const bw = x1 - x0, img = new ImageData(bw, y1 - y0), px = new Uint32Array(img.data.buffer);
  for (let i = 0, p = 0; i < runs.length; p += runs[i++]) {
    if (!(i & 1)) continue;
    for (let q = p, end = p + runs[i]; q < end;) {
      const y = Math.floor(q / W), stop = Math.min(end, (y + 1) * W), o = (y - y0) * bw - y * W - x0;
      px.fill(0xFFFFFFFF, q + o, stop + o); q = stop;
    }
  }
  return { img, x: x0, y: y0, bbox: [x0, y0, x1, y1] };
}

// The area an edit really changes (expansion + inward soft edge), as a small tinted canvas for the overlay.
// Same maths as koo_spm/masks.py on a reduced grid; display only.
export function effectiveMask(full, W, H, expand, feather, color) {
  const s = Math.min(1, 512 / Math.max(W, H)), w = Math.max(1, Math.round(W * s)), h = Math.max(1, Math.round(H * s));
  const c = makeCanvas(w, h), g = c.getContext("2d", { willReadFrequently: true });
  g.drawImage(full, 0, 0, w, h);
  const id = g.getImageData(0, 0, w, h), d = id.data, n = w * h, sel = new Uint8Array(n);
  for (let i = 0; i < n; i++) sel[i] = d[i * 4 + 3] >= 128 ? 1 : 0;
  const auth = new Uint8Array(n), e = expand * s, f = Math.max(0.001, feather * s);
  if (e > 0) { const t = distance(sel, w, h, 1); for (let i = 0; i < n; i++) auth[i] = t[i] <= e ? 1 : 0; }
  else if (e < 0) { const t = distance(sel, w, h, 0); for (let i = 0; i < n; i++) auth[i] = t[i] > -e ? 1 : 0; }
  else auth.set(sel);
  const t = distance(auth, w, h, 0), rgb = [1, 3, 5].map((k) => parseInt(color.slice(k, k + 2), 16));
  for (let i = 0; i < n; i++) {
    const u = auth[i] ? Math.min(1, t[i] / f) : 0;
    d[i * 4] = rgb[0]; d[i * 4 + 1] = rgb[1]; d[i * 4 + 2] = rgb[2]; d[i * 4 + 3] = Math.round(255 * u * u * (3 - 2 * u));
  }
  g.putImageData(id, 0, 0);
  return c;
}

// exact Euclidean distance of every pixel to the nearest pixel whose value is `target` (method of Felzenszwalb and Huttenlocher)
function distance(a, w, h, target) {
  const INF = 1e12, out = new Float64Array(w * h), n = Math.max(w, h), f = new Float64Array(n), v = new Int32Array(n), z = new Float64Array(n + 1);
  for (let i = 0; i < a.length; i++) out[i] = a[i] === target ? 0 : INF;
  const pass = (len, off, step) => {
    for (let q = 0; q < len; q++) f[q] = out[off + q * step];
    let k = 0; v[0] = 0; z[0] = -INF; z[1] = INF;
    for (let q = 1; q < len; q++) {
      let s = (f[q] + q * q - f[v[k]] - v[k] * v[k]) / (2 * q - 2 * v[k]);
      while (s <= z[k]) { k--; s = (f[q] + q * q - f[v[k]] - v[k] * v[k]) / (2 * q - 2 * v[k]); }
      v[++k] = q; z[k] = s; z[k + 1] = INF;
    }
    k = 0;
    for (let q = 0; q < len; q++) { while (z[k + 1] < q) k++; out[off + q * step] = (q - v[k]) ** 2 + f[v[k]]; }
  };
  for (let x = 0; x < w; x++) pass(h, x, w);
  for (let y = 0; y < h; y++) pass(w, y * w, 1);
  for (let i = 0; i < out.length; i++) out[i] = Math.sqrt(out[i]);
  return out;
}
