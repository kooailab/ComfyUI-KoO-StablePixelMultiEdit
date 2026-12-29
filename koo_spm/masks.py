# Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
"""The areas of one edit, from the painted mask.

* authorized    the painted mask, grown or shrunk by `expand` pixels. Generated pixels are never written anywhere else.
* alpha         the soft edge: rises from the boundary of the authorized area inwards over `feather` pixels, 0 outside.
* conditioning  what the model may repaint. Wider than the authorized area, so the seam lies on generated pixels.

Everything is computed in a window around the mask. Distances are exact (Euclidean).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage


@dataclass
class RegionMasks:
    width: int                # of the picture
    height: int
    window: tuple             # (x0, y0, x1, y1) in the picture; the arrays below cover it
    authorized: np.ndarray    # bool
    alpha: np.ndarray         # float32 0..1
    conditioning: np.ndarray  # float32 0..1
    region: tuple             # bounding box of the conditioning area

    def on(self, array: np.ndarray, box) -> np.ndarray:
        """One of the arrays, placed on another box of the picture (0 where the window does not reach)."""
        out = np.zeros((box[3] - box[1], box[2] - box[0]), dtype=array.dtype)
        w = self.window
        x0, y0, x1, y1 = max(box[0], w[0]), max(box[1], w[1]), min(box[2], w[2]), min(box[3], w[3])
        if x1 > x0 and y1 > y0:
            out[y0 - box[1]:y1 - box[1], x0 - box[0]:x1 - box[0]] = array[y0 - w[1]:y1 - w[1], x0 - w[0]:x1 - w[0]]
        return out

    def everywhere(self) -> np.ndarray:
        """The authorized area on the whole picture."""
        return self.on(self.authorized, (0, 0, self.width, self.height))


def bounding_box(mask: np.ndarray):
    """(x0, y0, x1, y1), exclusive, or None for an empty mask."""
    rows, columns = np.flatnonzero(mask.any(axis=1)), np.flatnonzero(mask.any(axis=0))
    return (int(columns[0]), int(rows[0]), int(columns[-1]) + 1, int(rows[-1]) + 1) if rows.size else None


def _depth(area: np.ndarray, window, width, height, reach: int) -> np.ndarray:
    """Distance of every pixel of `area` to its boundary. The border of the picture does not count as a boundary."""
    x0, y0, x1, y1 = window
    pad = ((reach * (y0 == 0), reach * (y1 == height)), (reach * (x0 == 0), reach * (x1 == width)))
    d = ndimage.distance_transform_edt(np.pad(area, pad, mode="edge"))
    return d[pad[0][0]:pad[0][0] + area.shape[0], pad[1][0]:pad[1][0] + area.shape[1]].astype(np.float32)


def _grown(area: np.ndarray, by: float) -> np.ndarray:
    return ndimage.distance_transform_edt(~area).astype(np.float32) <= by


def build(painted: np.ndarray, expand: int, feather: int) -> RegionMasks | None:
    """All areas of one edit from its painted mask (bool [H,W]); None when nothing is left to change."""
    height, width = painted.shape
    box = bounding_box(painted)
    if box is None:
        return None
    expand, feather = int(expand), max(0, int(feather))
    margin = max(8, feather)                # how much wider the model may repaint
    sigma = margin / 4.0
    reach = max(0, expand) + margin + int(3 * sigma) + 4
    window = (max(0, box[0] - reach), max(0, box[1] - reach), min(width, box[2] + reach), min(height, box[3] + reach))
    area = painted[window[1]:window[3], window[0]:window[2]]
    if expand > 0:
        area = _grown(area, expand)
    elif expand < 0:
        area = area & (_depth(area, window, width, height, 2 - expand) > -expand)
    if not area.any():
        return None

    alpha = area.astype(np.float32)
    if feather:
        t = np.clip(_depth(area, window, width, height, feather + 2) / float(feather + 1), 0.0, 1.0)
        alpha = np.where(area, t * t * (3.0 - 2.0 * t), 0.0).astype(np.float32)
    soft = ndimage.gaussian_filter(_grown(area, margin).astype(np.float32), sigma=sigma, mode="nearest")
    conditioning = np.clip(np.maximum(soft, area), 0.0, 1.0).astype(np.float32)
    b = bounding_box(conditioning > 1e-3)
    region = (b[0] + window[0], b[1] + window[1], b[2] + window[0], b[3] + window[1])
    return RegionMasks(width, height, window, area, alpha, conditioning, region)
