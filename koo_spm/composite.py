# Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
"""Writing a generated patch into the picture, and proving that nothing else changed.

Only pixels with an alpha above 0 are written. All others keep their exact value: they are selected, not calculated.
Written pixels are put on the 8-bit grid, so a saved PNG holds exactly the picture that was checked.
"""

from __future__ import annotations

import numpy as np
import torch


def _to_8bit(x: torch.Tensor) -> torch.Tensor:
    return torch.floor(x.clamp(0.0, 1.0) * 255.0) / 255.0       # ComfyUI's Save Image rounds down as well


def blend(picture: torch.Tensor, patch: torch.Tensor, alpha: np.ndarray, box):
    """Blend `patch` [1,h,w,3] into `picture` [1,H,W,3] at `box`, in place.

    Returns a copy of the area before the change and the pixels that were written (bool [h,w]).
    """
    x0, y0, x1, y1 = box
    target = picture[:, y0:y1, x0:x1]
    before = target.clone()
    a = torch.from_numpy(alpha)[None, :, :, None]
    new = torch.nan_to_num(patch, nan=0.0, posinf=1.0, neginf=0.0).clamp(0.0, 1.0)
    target.copy_(torch.where(a > 0, _to_8bit(before * (1.0 - a) + new * a), before))
    return before, alpha > 0


def verify(before: torch.Tensor, after: torch.Tensor, written: np.ndarray) -> dict:
    """Compare two pictures [1,H,W,3] everywhere outside `written` (bool [H,W]). Passed means: not one value differs."""
    difference = torch.nan_to_num((after[0] - before[0]).abs().amax(dim=-1), nan=1.0)
    outside = difference[~torch.from_numpy(written)]
    changed = int((outside > 0).sum())
    return {"passed": changed == 0, "checked_pixels": int(outside.numel()), "changed_pixels": changed,
            "written_pixels": int(written.sum()), "max_abs_error": float(outside.max()) if changed else 0.0}
