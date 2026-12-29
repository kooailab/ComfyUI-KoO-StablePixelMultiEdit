# Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
"""The mask editor's document: up to ten edits, stored as JSON in the node's own widget.

Masks travel inside the workflow file (binary run lengths, a few KB each), so a saved workflow never
depends on side files. A mask is binary at full image resolution: what the editor shows after a reload is
exactly what the engine uses. Codec (mirrored in web/koo_spm/lib/state.js): row-major run lengths,
alternating 0 / 1 and starting with 0, as LEB128 varints, base64.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field

import numpy as np

MAX_EDITS = 10
EXPAND_RANGE = (-256, 512)
FEATHER_RANGE = (0, 512)


class StateError(ValueError):
    pass


def encode_mask(mask: np.ndarray) -> str:
    flat = np.asarray(mask, dtype=bool).ravel()
    if not flat.any():
        return ""
    edges = np.flatnonzero(flat[1:] != flat[:-1]) + 1
    bounds = np.concatenate(([0], edges, [flat.size]))
    runs = np.diff(bounds).tolist()
    if flat[0]:
        runs.insert(0, 0)
    out = bytearray()
    for r in runs:
        while r > 0x7F:
            out.append((r & 0x7F) | 0x80)
            r >>= 7
        out.append(r)
    return base64.b64encode(bytes(out)).decode("ascii")


def decode_mask(text: str, width: int, height: int) -> np.ndarray:
    n = width * height
    if not text:
        return np.zeros((height, width), dtype=bool)
    try:
        data = np.frombuffer(base64.b64decode(text, validate=True), dtype=np.uint8)
    except Exception as exc:
        raise StateError(f"a stored mask is damaged ({exc})") from None
    last = np.flatnonzero(data < 0x80)
    if last.size == 0 or last[-1] != data.size - 1:
        raise StateError("a stored mask is damaged (truncated)")
    starts = np.concatenate(([0], last[:-1] + 1))
    lengths = last - starts + 1
    if lengths.max() > 5:
        raise StateError("a stored mask is damaged (run too long)")
    runs = np.zeros(last.size, dtype=np.int64)
    for k in range(int(lengths.max())):
        sel = lengths > k
        runs[sel] |= (data[starts[sel] + k].astype(np.int64) & 0x7F) << (7 * k)
    if int(runs.sum()) != n:
        raise StateError(f"a stored mask covers {int(runs.sum())} pixels but the image has {n}")
    values = np.zeros(runs.size, dtype=bool)
    values[1::2] = True
    return np.repeat(values, runs).reshape(height, width)


@dataclass
class Edit:
    id: str
    name: str
    prompt: str
    enabled: bool
    expand: int
    feather: int
    variation: int
    color: str
    mask: np.ndarray            # bool [H,W], exactly as painted
    number: int = 0             # 1-based position in the editor's list (= priority)


@dataclass
class EditSet:
    """Output of the mask editor: the source image and its edits, in list order."""
    image: object               # torch [1,H,W,C]
    edits: list = field(default_factory=list)

    @property
    def size(self):
        return int(self.image.shape[2]), int(self.image.shape[1])


def _int(v, default, lo, hi):
    try:
        v = int(round(float(v)))
    except (TypeError, ValueError):
        v = default
    return max(lo, min(hi, v))


def parse(raw: str, image) -> EditSet:
    """Validate the editor document against the connected image."""
    if image.ndim != 4 or image.shape[-1] < 3:
        raise StateError("connect an RGB image")
    if image.shape[0] != 1:
        raise StateError(f"Multi Edit works on one image at a time, but {image.shape[0]} are connected")
    H, W = int(image.shape[1]), int(image.shape[2])
    out = EditSet(image=image)
    if not raw or not raw.strip():
        return out
    try:
        doc = json.loads(raw)
    except ValueError:
        raise StateError("the mask editor's data is not valid JSON") from None
    edits = doc.get("edits") if isinstance(doc, dict) else None
    if not isinstance(edits, list):
        raise StateError("the mask editor's data has no edit list")
    if len(edits) > MAX_EDITS:
        raise StateError(f"{len(edits)} edits found; the maximum is {MAX_EDITS}")
    dw, dh = int(doc.get("w") or 0), int(doc.get("h") or 0)
    painted = any(e.get("mask") for e in edits if isinstance(e, dict))
    if painted and (dw, dh) != (W, H):
        raise StateError(f"the masks were painted on a {dw} x {dh} image but the connected image is {W} x {H}. "
                         "Open the Mask Editor and choose 'Fit masks to this image' or 'Clear masks'.")
    for i, e in enumerate(edits):
        if not isinstance(e, dict):
            raise StateError(f"edit {i + 1} is damaged")
        out.edits.append(Edit(
            id=str(e.get("id") or f"edit_{i + 1}")[:64],
            name=str(e.get("name") or f"Edit {i + 1}")[:80],
            prompt=str(e.get("prompt") or "").strip(),
            enabled=bool(e.get("enabled", True)),
            expand=_int(e.get("expand"), 16, *EXPAND_RANGE),
            feather=_int(e.get("feather"), 16, *FEATHER_RANGE),
            variation=_int(e.get("variation"), 0, 0, 2 ** 31),
            color=str(e.get("color") or "#FF2E93")[:9],
            mask=decode_mask(e.get("mask") or "", W, H) if e.get("mask") else np.zeros((H, W), dtype=bool),
            number=i + 1,
        ))
    return out
