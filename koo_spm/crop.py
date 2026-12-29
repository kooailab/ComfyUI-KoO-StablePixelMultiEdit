# Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
"""Which part of the picture the model sees, and at what size.

A Frame is a rectangle of the picture plus the size it is generated at. It never leaves the picture, so nothing has
to be invented beyond the border. The generation size is found by trying the sizes the model accepts near the wanted
number of pixels and taking the one whose proportions match the frame best.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import torch
import torch.nn.functional as F

MAX_ASPECT = 1.5            # frames stay close to square: a narrow strip shows the model too little of the scene
MIN_SIDE = 341              # smallest side in picture pixels, so that tiny masks are understood
MIN_MARGIN = 96             # scene added to each direction at least (both sides together)
SIZE_SEARCH = 0.12          # how far the width may move from the ideal one while looking for matching proportions
SIZE_WEIGHT = 0.05          # matching proportions matters 20 times more than hitting the pixel count
MAX_OVER_BUDGET = 1.05


@dataclass(frozen=True)
class Frame:
    left: int
    top: int
    width: int
    height: int
    model_width: int
    model_height: int

    @property
    def box(self):
        return self.left, self.top, self.left + self.width, self.top + self.height

    @property
    def scale(self) -> float:
        """Generated pixels per picture pixel, along one side."""
        return math.sqrt(self.model_width * self.model_height / (self.width * self.height))


def scene(region, picture, context: float):
    """(left, top, width, height) of the surroundings of `region` (x0, y0, x1, y1) in a picture (W, H)."""
    sides = [region[2] - region[0], region[3] - region[1]]
    wanted = [max(s * context, s + MIN_MARGIN) for s in sides]
    shortest = max(max(wanted) / MAX_ASPECT, MIN_SIDE)
    size = [min(limit, round(max(w, shortest))) for w, limit in zip(wanted, picture)]
    start = []
    for axis in (0, 1):
        middle = (region[axis] + region[axis + 2]) / 2
        free = picture[axis] - size[axis]           # room to slide inside the picture
        start.append(int(sorted((0, round(middle - size[axis] / 2), free))[1]))
    return start[0], start[1], size[0], size[1]


def model_size(width: int, height: int, megapixels: float, step: int):
    """Sizes in multiples of `step`: best match of the proportions, then of the wanted number of pixels."""
    cells = megapixels * 1e6 / step ** 2
    ideal = math.sqrt(cells * width / height)
    best, best_cost = None, math.inf
    for columns in range(max(1, math.floor(ideal * (1 - SIZE_SEARCH))), math.ceil(ideal * (1 + SIZE_SEARCH)) + 1):
        exact = columns * height / width
        for rows in {max(1, math.floor(exact)), math.ceil(exact)}:
            stretch = abs(math.log(exact / rows))
            size = abs(math.log(columns * rows / cells))
            cost = stretch + SIZE_WEIGHT * size + (1 if columns * rows > cells * MAX_OVER_BUDGET else 0)
            if cost < best_cost:
                best, best_cost = (columns * step, rows * step), cost
    return best


def frame(region, picture, context: float, megapixels: float, step: int) -> Frame:
    left, top, width, height = scene(region, picture, context)
    return Frame(left, top, width, height, *model_size(width, height, megapixels, step))


def _resample(t: torch.Tensor, width: int, height: int, smooth: bool = False) -> torch.Tensor:
    """[1,h,w,C] to another size: bicubic when it grows, area-weighted bilinear when it shrinks (or for masks)."""
    if t.shape[1:3] == (height, width):
        return t
    grows = width * height > t.shape[1] * t.shape[2]
    out = F.interpolate(t.permute(0, 3, 1, 2), size=(height, width), mode="bicubic" if grows and not smooth else "bilinear",
                        align_corners=False, antialias=True)
    return out.clamp(0.0, 1.0).permute(0, 2, 3, 1)


def cut(picture: torch.Tensor, f: Frame) -> torch.Tensor:
    """What the model gets: [1, model_height, model_width, C] from a picture [1,H,W,C]."""
    x0, y0, x1, y1 = f.box
    return _resample(picture[:, y0:y1, x0:x1], f.model_width, f.model_height).contiguous()


def cut_mask(mask: torch.Tensor, f: Frame) -> torch.Tensor:
    """A mask of the frame [height, width] at the model's size: [1, model_height, model_width]."""
    return _resample(mask[None, :, :, None], f.model_width, f.model_height, smooth=True)[..., 0].contiguous()


def fit_back(generated: torch.Tensor, f: Frame) -> torch.Tensor:
    """A generated picture [1, model_height, model_width, 3] at the size of the frame in the original picture."""
    return _resample(generated.float(), f.width, f.height)
