# Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
"""KoO StablePixel Multi Edit engine.

    Independent   every edit is generated from the ORIGINAL image; the results are composited into one master
    Sequential    every edit is generated from the result of the edit before it

For each edit: crop the surroundings of its mask, generate, register the result on the source, then blend it
into the full-resolution master through the edit's own mask. The master is never resized, re-encoded or
colour-corrected: only pixels with a mask weight above zero are written, and that is verified on every run.

crop.py decides what the model sees, masks.py what may change, registration.py aligns, composite.py writes and checks.
"""

from __future__ import annotations

import time
import traceback
from dataclasses import asdict, dataclass

import numpy as np
import torch

from . import composite, crop, masks, registration
from .cache import GenerationCache
from .state import EditSet
from .version import ENGINE_REVISION, VERSION

INDEPENDENT = "Independent Multi Edit"
SEQUENTIAL = "Sequential Multi Edit"
MODES = (INDEPENDENT, SEQUENTIAL)
LATER_ON_TOP = "Later edits on top"
EARLIER_ON_TOP = "Earlier edits on top"
ON_ERROR = ("Auto", "Skip the edit", "Stop and keep finished edits", "Raise an error")
AUTO = "Auto"
DETAIL = {AUTO: None, "Fast (1 MP)": 1.05, "Balanced (2 MP)": 2.1, "High (4 MP)": 4.2}
AUTO_OVERSAMPLE = 2.0       # Auto generates twice as many pixels as the crop has, between 1 and 4 MP
PRESERVE = ("The change is {where} of the image. "
            "Keep the camera, composition, perspective, lighting and every other part of the image exactly unchanged.")
VARIATION_STEP = 1_000_003


class EditError(RuntimeError):
    pass


@dataclass
class Settings:
    mode: str = INDEPENDENT
    seed: int = 42
    detail: str = AUTO
    align: bool = True
    match_colour: bool = True
    overlap: str = LATER_ON_TOP
    context: float = 1.6
    guide: bool = True
    preserve_prompt: bool = True
    on_error: str = "Auto"


@dataclass
class Result:
    image: torch.Tensor
    source: torch.Tensor
    written: np.ndarray         # bool [H,W], every pixel any edit wrote (the effective mask)
    report: dict


# --------------------------------------------------------------------------- geometry

def auto_megapixels(region, picture, context) -> float:
    _, _, w, h = crop.scene(region, picture, context)
    return min(4.2, max(1.05, AUTO_OVERSAMPLE * w * h / 1e6))


def where_in(region, box) -> str:
    """Position of the region inside the crop, in words: the model sees the crop, not the mask."""
    def third(a0, a1, b0, b1, names):
        t = ((a0 + a1) / 2 - b0) / max(1, b1 - b0)
        return names[0] if t < 0.36 else names[1] if t > 0.64 else ""
    v = third(region[1], region[3], box[1], box[3], ("upper", "lower"))
    h = third(region[0], region[2], box[0], box[2], ("left", "right"))
    return f"in the {' '.join(x for x in (v, h) if x)} part" if v or h else "in the centre"


# --------------------------------------------------------------------------- run

def _is_oom(exc) -> bool:
    return isinstance(exc, torch.cuda.OutOfMemoryError) or "out of memory" in str(exc).lower()


def _free_memory():
    try:
        import comfy.model_management as mm
        mm.unload_all_models()
        mm.soft_empty_cache()
    except Exception:
        pass


def _memory() -> dict:
    out = {}
    if torch.cuda.is_available():       # whole card, other programs included; ComfyUI fills free memory with model weights
        free, total = torch.cuda.mem_get_info()
        out["gpu_in_use_mb"], out["gpu_total_mb"] = round((total - free) / 2 ** 20), round(total / 2 ** 20)
    try:
        import psutil
        out["process_ram_mb"] = round(psutil.Process().memory_info().rss / 2 ** 20)
        out["system_ram_used_mb"] = round(psutil.virtual_memory().used / 2 ** 20)
    except Exception:
        pass
    return out


def run(edit_set: EditSet, backend, settings: Settings, cache: GenerationCache | None = None, progress=None,
        check_interrupt=None, align_to: int = 32) -> Result:
    """Run every enabled edit. Interruptions propagate; finished generations stay in the cache."""
    progress = progress or (lambda *_: None)
    check_interrupt = check_interrupt or (lambda: None)
    t_run = time.time()

    source = edit_set.image[:1].detach().to("cpu", torch.float32)
    master = source.clone()
    W, H = edit_set.size
    independent = settings.mode == INDEPENDENT
    written = np.zeros((H, W), dtype=bool)
    entries, todo = [], []
    for e in edit_set.edits:
        entry = {"number": e.number, "id": e.id, "name": e.name, "prompt": e.prompt, "status": "waiting", "warnings": []}
        entries.append(entry)
        if not e.enabled:
            entry["status"] = "off"
            continue
        rm = masks.build(e.mask, e.expand, e.feather)
        if rm is None:
            entry.update(status="skipped", reason="no mask painted" if not e.mask.any() else "the mask disappears at this expansion")
        elif not e.prompt:
            entry.update(status="skipped", reason="no prompt")
        else:
            todo.append((e, rm, entry))

    overlaps = _overlaps(todo)
    for (e, _, entry) in todo:
        if e.id in overlaps:
            entry["overlaps"] = overlaps[e.id]
            before = [str(o["edit"]) for o in overlaps[e.id] if o["edit"] < e.number]
            if independent and before:
                entry["warnings"].append(f"Overlaps edit {' and '.join(before)}. Both start from the original image. "
                                         "Choose Sequential if this edit should build on the other.")

    stop_on_error = settings.on_error == ON_ERROR[2] or (settings.on_error == ON_ERROR[0] and not independent)
    # Independent mode with "Earlier edits on top" only changes the compositing order: every edit is generated
    # from the original anyway, and drawing the earlier edit last keeps its soft edge intact.
    order = list(reversed(todo)) if independent and settings.overlap == EARLIER_ON_TOP else todo
    stopped = None
    for n, (e, rm, entry) in enumerate(order, 1):
        if stopped:
            entry.update(status="not run", reason=f"edit {stopped} failed before it")
            continue
        check_interrupt()
        t0 = time.time()
        label = f"Edit {n} of {len(order)}: {e.name}"
        try:
            _one_edit(e, rm, entry, source if independent else master, master, written, backend, settings, cache, align_to,
                      lambda text, label=label: progress(f"{label} - {text}"), check_interrupt)
            entry["status"] = "done"
        except Exception as exc:  # noqa: BLE001 - interruptions are BaseException and pass through
            entry.update(status="failed", reason=str(exc) or type(exc).__name__)
            if settings.on_error == ON_ERROR[3]:
                raise EditError(f"{e.name}: {exc}") from exc
            print(f"[KoO StablePixel Multi Edit] {e.name} failed: {exc}\n{traceback.format_exc()}")
            if _is_oom(exc):
                _free_memory()
            if stop_on_error:
                stopped = e.number
        entry["seconds"] = round(time.time() - t0, 2)

    check = composite.verify(source[..., :3], master[..., :3], written)
    if not check["passed"]:     # cannot happen by construction; never hand out a damaged image if it does
        raise EditError(f"pixel check failed: {check['changed_pixels']} pixels outside the masks changed")
    counts = {k: sum(1 for x in entries if x["status"] == k) for k in ("done", "failed", "skipped", "off", "not run")}
    report = {
        "product": "KoO StablePixel Multi Edit - SenseNova Edition", "version": VERSION, "engine_revision": ENGINE_REVISION,
        "image": [W, H], "settings": asdict(settings), "backend": backend.describe(), "edits": entries, "counts": counts,
        "preservation": {"passed": check["passed"], "pixels_outside_masks": check["checked_pixels"],
                         "changed_outside_masks": check["changed_pixels"], "pixels_written": check["written_pixels"],
                         "max_error_outside": check["max_abs_error"]},
        "seconds": round(time.time() - t_run, 2), "memory": _memory(),
    }
    return Result(master, source, written, report)


def _overlaps(todo):
    out = {}
    fulls = [(e, rm.everywhere()) for e, rm, _ in todo] if len(todo) > 1 else []
    for i, (a, ma) in enumerate(fulls):
        for b, mb in fulls[i + 1:]:
            n = int((ma & mb).sum())
            if n:
                out.setdefault(a.id, []).append({"edit": b.number, "pixels": n})
                out.setdefault(b.id, []).append({"edit": a.number, "pixels": n})
    return out


def _one_edit(e, rm, entry, base, master, written, backend, settings, cache, align_to, say, check_interrupt):
    H, W = master.shape[1:3]
    megapixels = DETAIL[settings.detail] or auto_megapixels(rm.region, (W, H), settings.context)
    prompt = e.prompt
    if settings.preserve_prompt:
        x, y, w, h = crop.scene(rm.region, (W, H), settings.context)
        where = where_in(rm.region, (x, y, x + w, y + h))
        prompt = f"{e.prompt.rstrip()}\n\n{PRESERVE.format(where=where)}"
    seed = (settings.seed + e.variation * VARIATION_STEP) % 2 ** 63

    stored = frame = None
    for attempt in range(3):
        frame = crop.frame(rm.region, (W, H), settings.context, megapixels, align_to)
        box, size = frame.box, (frame.model_width, frame.model_height)
        seen = crop.cut(base[..., :3], frame)
        region = crop.cut_mask(torch.from_numpy(rm.on(rm.conditioning, box)), frame)
        key = cache.key(seen, region if settings.guide else None, {
            "rev": ENGINE_REVISION, "prompt": prompt, "seed": seed, "backend": backend.signature, "guide": settings.guide}) if cache else None
        stored = cache.load(key) if cache else None
        entry["reused"] = stored is not None
        if stored is not None:
            break
        say("generating")
        try:
            gen = backend.generate(seen, region, prompt, seed, settings.guide)
        except Exception as exc:
            if not _is_oom(exc) or attempt == 2:
                raise
            _free_memory()
            if attempt == 1:    # first retry: same size on a clean card; second: a smaller crop
                megapixels *= 0.6
                entry["warnings"].append(f"out of memory: generated at {megapixels:.1f} MP instead")
            continue
        if (gen.image.shape[1], gen.image.shape[0]) != size:
            raise EditError(f"the model returned {gen.image.shape[1]} x {gen.image.shape[0]}, expected {size[0]} x {size[1]}")
        if not torch.isfinite(gen.image).all():
            raise EditError("the model returned an invalid image")
        stored = GenerationCache.quantize(gen.image)
        entry["timing"] = gen.seconds
        if cache:
            cache.save(key, stored)
        break
    check_interrupt()

    say("aligning and blending")
    generated = GenerationCache.restore(stored)
    seen_np = seen[0].numpy()
    ring = region[0].numpy() < 0.01
    entry.update(seed=seed, effective_prompt=prompt, crop=list(box), context=[frame.width, frame.height],
                 model_size=list(size), scale=round(frame.scale, 3))
    if frame.scale < 0.8:
        entry["warnings"].append(f"this region is larger than the model works at: it is generated at {frame.scale:.0%} of the image's resolution")
    if settings.align:
        reg = registration.estimate(seen_np, generated, ring)
        if reg["matrix"] is not None:
            generated = registration.apply(generated, reg["matrix"])
        elif reg["status"] == "unreliable" and not reg.get("plain"):
            entry["warnings"].append("alignment not applied: " + reg["reason"])
        entry["alignment"] = reg
    if settings.match_colour:
        near = _near(region[0].numpy(), max(size) // 8)
        generated, entry["colour"] = registration.match_colour(seen_np, generated, ring, near)

    patch = crop.fit_back(torch.from_numpy(generated.astype(np.float32)).unsqueeze(0), frame)
    view = master[..., :3]
    before, write = composite.blend(view, patch, rm.on(rm.alpha, box), box)
    x0, y0, x1, y1 = box
    check = composite.verify(before, view[:, y0:y1, x0:x1], write)
    if not check["passed"]:
        view[:, y0:y1, x0:x1, :] = before
        raise EditError("pixel check failed; the edit was removed again")
    written[y0:y1, x0:x1] |= write
    entry.update(pixels_written=int(write.sum()), bbox=[a + b for a, b in zip(masks.bounding_box(write) or (0, 0, 0, 0), (x0, y0, x0, y0))])


def _near(region: np.ndarray, radius: int) -> np.ndarray:
    import cv2
    far = cv2.distanceTransform((region < 0.01).astype(np.uint8), cv2.DIST_L2, 3)
    return far <= radius


def difference_image(result: Result) -> torch.Tensor:
    """What changed: the source in dark grey, changes in KoO pink by strength, anything outside a mask in red."""
    src, out = result.source[0, ..., :3], result.image[0, ..., :3]
    diff = (out - src).abs().amax(dim=-1)
    grey = (src @ torch.tensor([0.299, 0.587, 0.114])).unsqueeze(-1) * 0.28 + 0.03
    img = grey.repeat(1, 1, 3)
    strength = (diff * 4).clamp(0, 1).sqrt().unsqueeze(-1)
    img = img * (1 - strength) + torch.tensor([1.0, 0.18, 0.576]) * strength
    outside = (diff > 0) & ~torch.from_numpy(result.written)
    img[outside] = torch.tensor([1.0, 0.0, 0.0])
    return img.unsqueeze(0)
