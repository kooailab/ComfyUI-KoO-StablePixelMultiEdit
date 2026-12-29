// Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
// KoO StablePixel Multi Edit - ComfyUI frontend extension: the mask editor, preview and info widgets.
import { app } from "../../../scripts/app.js";
import { api } from "../../../scripts/api.js";
import { h } from "./lib/dom.js";
import { MaskEditor } from "./lib/editor.js";

if (!document.getElementById("koo-spm-css")) document.head.appendChild(h("link", { id: "koo-spm-css", rel: "stylesheet", href: new URL("./spm.css", import.meta.url).href }));

const EDITOR = "KoOSPMMaskEditor", MODEL = "KoOSPMSenseNova", RUN = "KoOSPMMultiEdit", PREVIEW = "KoOSPMPreview", INFO = "KoOSPMInfo";
const COLOR = "#2A1024", BG = "#1B1720";
const view = (f) => api.apiURL(`/view?${new URLSearchParams({ filename: f.filename, type: f.type || "input", subfolder: f.subfolder || "" })}`);
const vueNodes = () => { try { return !!app.extensionManager?.setting?.get?.("Comfy.VueNodes.Enabled"); } catch (_) { return false; } };

// ------------------------------------------------------------------ mask editor
function linkOf(graph, id) { return id == null ? null : graph.getLink ? graph.getLink(id) : graph.links?.get?.(id) ?? graph.links?.[id]; }

function sourceOf(node) {
  const graph = node.graph || app.graph;
  let n = node, slot = "image";
  for (let i = 0; i < 20; i++) {          // through reroutes
    const inp = n.inputs?.find((x) => x.name === slot) || (n !== node ? n.inputs?.[0] : null), link = linkOf(graph, inp?.link);
    if (!link) return { key: "none", url: null, wait: "Connect a Load Image node" };
    n = graph.getNodeById(link.origin_id); slot = "";
    if (!n) return { key: "none", url: null, wait: "Connect a Load Image node" };
    if (n.type !== "Reroute") break;
  }
  const v = n.widgets?.find((w) => w.name === "image")?.value;
  const single = /^LoadImage/.test(n.type || "");
  if (single && typeof v === "string" && v) {
    const type = v.match(/\s*\[(input|output|temp)\]$/)?.[1] || "input", path = v.replace(/\s*\[(input|output|temp)\]$/, ""), k = path.lastIndexOf("/");
    return { key: `f:${type}:${path}`, url: view({ filename: path.slice(k + 1), subfolder: k >= 0 ? path.slice(0, k) : "", type }) };
  }
  const last = node.__spmSource;
  if (last) return { key: `r:${last.filename}`, url: view(last) };
  return { key: `w:${n.id}`, url: null, wait: "Run the workflow once: the picture then appears here" };
}

function buildEditor(node) {
  const w = node.widgets.find((x) => x.name === "edits");
  const ed = new MaskEditor({
    read: () => w.value, write: (t) => { w.value = t; app.graph?.setDirtyCanvas?.(true, false); }, source: () => sourceOf(node),
    wheel: (e) => { if (vueNodes()) return; e.preventDefault(); app.canvas.processMouseWheel(e); },
  });
  node.__spm = ed;
  return ed.mount;
}

// ------------------------------------------------------------------ preview
function slider(a, b) {
  const top = h("img", { src: b, draggable: "false", alt: "After" }), line = h("div", { class: "line" }), box = h("div", { class: "cmp" }, h("img", { src: a, draggable: "false", alt: "Before" }), top, line, h("span", { class: "l" }, "Before"), h("span", { class: "r" }, "After"));
  const set = (f) => { top.style.clipPath = `inset(0 0 0 ${f * 100}%)`; line.style.left = `${f * 100}%`; };
  const move = (e) => { const r = box.getBoundingClientRect(); set(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width))); };
  box.addEventListener("pointerdown", (e) => { e.stopPropagation(); e.preventDefault(); box.setPointerCapture(e.pointerId); move(e); });
  box.addEventListener("pointermove", (e) => { if (e.buttons) { e.stopPropagation(); move(e); } });
  set(0.5);
  return box;
}

const STATUS = { done: "Done", failed: "Failed", skipped: "Skipped", off: "Off", "not run": "Not run" };
function alignText(a) {
  if (!a) return "";
  const px = a.max_shift_px == null ? "" : `${a.max_shift_px < 0.05 ? "0.0" : a.max_shift_px.toFixed(1)} px`;
  return a.status === "corrected" ? `shift ${px} corrected` : a.status === "aligned" ? `aligned (${px})` : a.plain ? "plain area, no shift visible" : "not aligned";
}

function buildPreview(node) {
  const badge = h("span", { class: "badge" }, "Not run yet"), stage = h("div", { class: "pv-view" }, h("div", { class: "ed-empty" }, "Run the workflow to compare")), list = h("div", { class: "pv-list" });
  let mode = "cmp", data = null;
  const tab = (id, label, title) => { const b = h("button", { type: "button", class: "b wide", title }, label); b.addEventListener("click", (e) => { e.stopPropagation(); mode = id; draw(); }); return b; };
  const tabs = { cmp: tab("cmp", "Before / After", "Drag the line to compare"), diff: tab("diff", "Difference", "Changed pixels in pink. Anything changed outside a mask would be red.") };
  const root = h("div", { class: "kspm kspm-pv" }, h("div", { class: "ed-bar" }, tabs.cmp, tabs.diff, h("i", { class: "gap" }), badge), stage, list);
  for (const t of ["pointerdown", "mousedown"]) root.addEventListener(t, (e) => e.stopPropagation());
  function draw() {
    for (const [k, b] of Object.entries(tabs)) b.classList.toggle("on", k === mode);
    if (!data) return;
    const [a, b, d] = data.views.map(view), r = data.report, p = r.preservation;
    stage.replaceChildren(mode === "diff" ? h("img", { class: "one", src: d, alt: "Difference", draggable: "false" }) : slider(a, b));
    badge.className = `badge ${p.passed ? "ok" : "bad"}`;
    badge.textContent = p.passed ? "Outside the masks: 0 pixels changed" : `${p.changed_outside_masks} pixels changed outside!`;
    badge.title = `${p.pixels_outside_masks.toLocaleString()} pixels outside the masks compared, ${p.pixels_written.toLocaleString()} pixels written`;
    list.replaceChildren(...r.edits.map((e) => h("div", { class: `pv-row ${e.status.replace(" ", "-")}` }, h("b", {}, e.number), h("span", { class: "n", title: e.prompt }, e.name),
      h("span", { class: "s" }, STATUS[e.status] || e.status), h("span", { class: "d", title: e.alignment?.reason || "" }, e.status === "done" ? [e.reused ? "reused" : `${e.seconds} s`, alignText(e.alignment)].filter(Boolean).join(" · ") : e.reason || ""),
      e.warnings?.length ? h("span", { class: "w" }, e.warnings.join(" ")) : null)),
    h("div", { class: "pv-sum" }, `${r.settings.mode} · ${r.image[0]} × ${r.image[1]} · ${r.seconds} s`));
  }
  node.__spmOutput = (o) => { if (o?.koo_spm_report?.[0] && o.koo_spm_views) { data = { report: o.koo_spm_report[0], views: o.koo_spm_views }; draw(); } };
  draw();
  return root;
}

// ------------------------------------------------------------------ info
function buildInfo() {
  const S = (t, ...x) => h("section", {}, h("h4", {}, t), ...x), li = (...x) => h("ul", {}, x.map((t) => h("li", { html: t })));
  const root = h("div", { class: "kspm kspm-info" },
    S("How to use", h("ol", {}, ["Load an image. It appears in the Mask Editor.", "Paint the area to change and write what should change there.", "Click <b>Add edit</b> for the next area (up to 10).", "Click <b>Run</b> once. All edits are done in one go."].map((t) => h("li", { html: t })))),
    S("Two modes", li("<b>Independent</b> (recommended): every edit starts from your original image, so edits cannot influence each other. Where masks overlap, the later edit is on top. You can change this in Advanced.",
      "<b>Sequential</b>: every edit starts from the result of the edit before it. Use it to build on a change, for example first a new sofa, then a cushion on it. Also choose it when masks overlap.")),
    S("Masks", li("Cover the whole object plus a small margin. Parts you leave out keep their old look.", "<b>Expand</b> grows or shrinks the mask. <b>Feather</b> is the soft edge. It lies inside the mask.", "The pale area around a painted mask shows what will really change.", "Pixels outside the masks stay exactly as they were. The Preview node checks this after every run.")),
    S("Prompts", li("Describe one change per edit: <i>Paint the door dark red.</i>", "The model sees only the surroundings of the mask. Name the object instead of its place in the whole picture.", "Not happy with one result? Use <b>New variation</b> on that edit. The others are reused.")),
    S("Settings", li("Keep <b>Turbo</b> and <b>Auto</b> detail to begin with.", "<b>Quality</b> takes about 4 times as long. Try it when Turbo ignores part of the prompt.", "If an edit needs more freedom, switch off <b>guide_with_mask</b> in Advanced. Shift is then measured and corrected.")),
    S("Shortcuts", h("p", {}, "B brush · E eraser · R rectangle · L lasso · H move · [ ] size · O original · 0 fit · F large editor · Ctrl+Z undo · Alt erase · 1-9 select edit. Click the picture first, then the wheel zooms it.")));
  root.addEventListener("wheel", (e) => { if (root.scrollHeight > root.clientHeight + 1 && !e.ctrlKey) e.stopPropagation(); else if (!vueNodes()) { e.preventDefault(); app.canvas.processMouseWheel(e); } }, { passive: false });
  return h("div", { class: "kspm-infobox" }, root);
}

// ------------------------------------------------------------------ advanced switch (classic canvas; Nodes 2.0 has its own)
function advanced(node) { return (node.widgets || []).filter((w) => w.options?.advanced || w.advanced); }
function syncAdvanced(node) {
  const show = vueNodes() || !!node.properties?.koo_show_advanced;
  for (const w of advanced(node)) w.hidden = !show;
  if (node.__spmAdv) { node.__spmAdv.textContent = `${node.properties?.koo_show_advanced ? "▾" : "▸"} Advanced (${advanced(node).length})`; node.__spmAdv.style.display = vueNodes() ? "none" : ""; }
}
function buildAdvanced(node) {
  node.__spmAdv = h("button", { type: "button", class: "adv" });
  node.__spmAdv.addEventListener("click", (e) => {
    e.stopPropagation();
    node.properties ||= {}; node.properties.koo_show_advanced = !node.properties.koo_show_advanced;
    syncAdvanced(node); node.setSize([node.size[0], node.computeSize()[1]]); node.setDirtyCanvas(true, true);
  });
  return h("div", { class: "kspm kspm-adv" }, node.__spmAdv);
}

//            builder        min height  default size
const NODES = { [EDITOR]: [buildEditor, 560, [640, 760]], [PREVIEW]: [buildPreview, 360, [640, 620]], [INFO]: [buildInfo, 200, [420, 760]], [RUN]: [buildAdvanced, 24, [340, 0]], [MODEL]: [buildAdvanced, 24, [340, 0]] };

app.registerExtension({
  name: "koo.stablePixelMultiEdit",
  async beforeRegisterNodeDef(nodeType, def) {
    const spec = NODES[def.name];
    if (!spec) return;
    const chain = (name, fn) => { const old = nodeType.prototype[name]; nodeType.prototype[name] = function (...a) { const r = old?.apply(this, a); fn.apply(this, a); return r; }; };
    chain("onNodeCreated", function () {
      this.color = COLOR; this.bgcolor = BG;
      const hid = this.widgets?.find((w) => w.name === "edits");
      if (def.name === EDITOR && hid) { hid.hidden = true; hid.options = { ...hid.options, hidden: true }; hid.computeSize = () => [0, -4]; }
      const [build, min, size] = spec;
      this.addDOMWidget("koo_spm", "koo_spm", build(this), { serialize: false, hideOnZoom: false, getMinHeight: () => min, ...(min === 24 ? { getMaxHeight: () => 24 } : {}) });
      syncAdvanced(this);
      this.setSize([Math.max(this.size[0], size[0]), size[1] || this.computeSize()[1]]);
    });
    chain("onConfigure", function () { this.__spm?.load(); syncAdvanced(this); });
    chain("onExecuted", function (o) { if (o?.koo_spm_source) this.__spmSource = o.koo_spm_source[0]; this.__spmOutput?.(o); });
    chain("onRemoved", function () { this.__spm?.destroy(); });
  },
});
