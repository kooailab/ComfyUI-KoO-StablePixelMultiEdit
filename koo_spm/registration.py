# Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
"""Geometric and colour registration of a generated crop against the source crop.

The generator should leave everything around the edit where it was. This module measures whether it did,
using only the *surroundings* (pixels the edit was not meant to touch), and corrects the generated crop
before it is composited. The source image itself is never warped or re-coloured.

Alignment is applied only when it is proven:

* the surroundings must hold enough pixels and enough texture to measure anything;
* the estimate must converge and stay small (a real pixel shift, not a different composition);
* the corrected surroundings must match the source clearly better than the uncorrected ones.

Otherwise the crop is used unwarped and the reason is reported.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

WORK_SIDE = 1024            # estimation resolution (long side); ECC is sub-pixel at this size
MIN_RING_FRACTION = 0.06    # surroundings needed, as a fraction of the crop
MIN_TEXTURE = 0.004         # mean gradient of the surroundings (0..1 grey levels per pixel)
MAX_SHIFT = 0.03            # largest accepted displacement, fraction of the crop's long side
NEGLIGIBLE_PX = 0.15        # displacement (model pixels) not worth a resampling
MIN_GAIN = 0.03             # the residual must drop at least this much
BROKEN_RESIDUAL = 0.075     # mean structure error of surroundings that no longer show the same scene


def _gray(img: np.ndarray) -> np.ndarray:
    return (img[..., 0] * 0.299 + img[..., 1] * 0.587 + img[..., 2] * 0.114).astype(np.float32)


def _structure(gray: np.ndarray) -> np.ndarray:
    """Local-contrast image: removes slow lighting differences, keeps edges."""
    low = cv2.GaussianBlur(gray, (0, 0), 12)
    return cv2.GaussianBlur(gray, (0, 0), 1.0) - low


def _residual(a, b, m) -> float:
    d = np.abs(a - b)[m]
    if d.size == 0:
        return 0.0
    # trimmed mean: objects the model really changed outside the mask must not dominate
    k = max(1, int(d.size * 0.9))
    return float(np.partition(d, k - 1)[:k].mean())


def _warp(img, M, size, interp):
    return cv2.warpAffine(img, M, size, flags=interp | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)


def _max_displacement(M, bbox) -> float:
    x0, y0, x1, y1 = bbox
    pts = np.array([[x0, y0, 1], [x1, y0, 1], [x0, y1, 1], [x1, y1, 1], [(x0 + x1) / 2, (y0 + y1) / 2, 1]], np.float64)
    moved = pts @ M.T
    return float(np.hypot(*(moved - pts[:, :2]).T).max())


def estimate(source: np.ndarray, generated: np.ndarray, ring: np.ndarray) -> dict:
    """Measure how `generated` moved relative to `source` (both [h,w,3] float in 0..1).

    ring: bool [h,w], the surroundings. Returns a report; report["matrix"] (2x3, maps source coordinates to
    generated coordinates) is set only when applying it is safe and useful.
    """
    h, w = ring.shape
    rep = {"status": "unreliable", "reason": "", "matrix": None, "shift_px": None, "max_shift_px": None, "model": None,
           "residual_before": None, "residual_after": None}
    if ring.mean() < MIN_RING_FRACTION:
        rep["reason"] = "too little unchanged surrounding to measure against"
        return rep

    s = min(1.0, WORK_SIDE / max(h, w))
    ww, wh = max(8, round(w * s)), max(8, round(h * s))
    sx, sy = ww / w, wh / h
    if s < 1:
        src = cv2.resize(source, (ww, wh), interpolation=cv2.INTER_AREA)
        gen = cv2.resize(generated, (ww, wh), interpolation=cv2.INTER_AREA)
        m = cv2.resize(ring.astype(np.uint8), (ww, wh), interpolation=cv2.INTER_NEAREST).astype(bool)
    else:
        src, gen, m = source, generated, ring
    a, b = _structure(_gray(src)), _structure(_gray(gen))
    gx, gy = np.gradient(cv2.GaussianBlur(_gray(src), (0, 0), 1.0))
    texture = float((np.abs(gx) + np.abs(gy))[m].mean())
    before = _residual(a, b, m)
    rep.update(residual_before=round(before, 5), texture=round(texture, 5))
    if texture < MIN_TEXTURE:
        rep.update(reason="the surroundings are too plain to measure a shift", plain=True)
        return rep

    mask8 = m.astype(np.uint8) * 255
    # coarse start: phase correlation of the surroundings only
    win = cv2.createHanningWindow((ww, wh), cv2.CV_32F)
    starts = [np.eye(2, 3, dtype=np.float32)]
    try:
        (dx, dy), response = cv2.phaseCorrelate(np.where(m, a, 0).astype(np.float32), np.where(m, b, 0).astype(np.float32), win)
        if response > 0.05 and math.hypot(dx, dy) > 0.3 and math.hypot(dx, dy) < 2 * MAX_SHIFT * max(ww, wh):
            starts.append(np.array([[1, 0, dx], [0, 1, dy]], dtype=np.float32))
    except cv2.error:
        pass

    ys, xs = np.nonzero(~m)
    bbox = (xs.min(), ys.min(), xs.max(), ys.max()) if xs.size else (0, 0, ww, wh)
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 60, 1e-5)
    best = None
    for model, code in (("translation", cv2.MOTION_TRANSLATION), ("affine", cv2.MOTION_AFFINE)):
        init = [best[1]] if (best is not None and model == "affine") else starts
        for M0 in init:
            try:
                cc, M = cv2.findTransformECC(a, b, M0.copy(), code, crit, mask8, 5)
            except cv2.error:
                continue
            disp = _max_displacement(M.astype(np.float64), bbox)
            lin = np.abs(M[:, :2] - np.eye(2)).max()
            if not np.isfinite(M).all() or disp > MAX_SHIFT * max(ww, wh) or lin > 0.04:
                continue
            after = _residual(a, _warp(b, M, (ww, wh), cv2.INTER_LINEAR), m)
            # a more flexible model must earn its freedom
            if best is None or after < best[2] * (0.95 if model == "affine" else 1.0):
                best = (model, M, after, disp, float(cc))
    if best is None:
        rep["reason"] = "no stable alignment found; the model changed the composition around the edit"
        return rep

    model, M, after, disp, cc = best
    M = M.astype(np.float64)
    full = np.array([[M[0, 0], M[0, 1] * sy / sx, M[0, 2] / sx], [M[1, 0] * sx / sy, M[1, 1], M[1, 2] / sy]])
    # half-pixel centres of the reduced images
    full[0, 2] += (0.5 / sx - 0.5) * 1 - (full[0, 0] * (0.5 / sx - 0.5) + full[0, 1] * (0.5 / sy - 0.5))
    full[1, 2] += (0.5 / sy - 0.5) * 1 - (full[1, 0] * (0.5 / sx - 0.5) + full[1, 1] * (0.5 / sy - 0.5))
    cx, cy = (bbox[0] + bbox[2]) / 2 / sx, (bbox[1] + bbox[3]) / 2 / sy
    centre = full @ np.array([cx, cy, 1.0]) - np.array([cx, cy])
    disp_full = disp / min(sx, sy)
    rep.update(model=model, shift_px=[round(float(v), 3) for v in centre], max_shift_px=round(disp_full, 3),
               residual_after=round(after, 5), correlation=round(cc, 4))
    if min(before, after) > BROKEN_RESIDUAL:
        rep["reason"] = "the surroundings no longer show the same scene"
        return rep
    if disp_full < NEGLIGIBLE_PX:
        rep.update(status="aligned", reason="already in place", residual_after=rep["residual_before"])
        return rep
    if after > before * (1 - MIN_GAIN):
        rep.update(status="aligned", reason="no correction improves the match", residual_after=rep["residual_before"])
        return rep
    rep.update(status="corrected", reason="", matrix=full.tolist())
    return rep


def apply(generated: np.ndarray, matrix) -> np.ndarray:
    """Resample the generated crop once, onto the source geometry."""
    h, w = generated.shape[:2]
    return np.clip(_warp(generated, np.asarray(matrix, np.float64), (w, h), cv2.INTER_LANCZOS4), 0.0, 1.0)


def match_colour(source: np.ndarray, generated: np.ndarray, ring: np.ndarray, near: np.ndarray):
    """Small per-channel gain / offset that brings the generated surroundings back to the source's colours.

    Measured where the scene is unchanged (close to the edit first), limited to a subtle correction, and used
    only when it lowers the error. Returns (image, report).
    """
    rep = {"status": "unreliable", "gain": None, "offset": None, "error_before": None, "error_after": None}
    m = ring & near
    if m.sum() < 2000:
        m = ring
    if m.sum() < 2000:
        return generated, rep
    s, g = source[m].astype(np.float64), generated[m].astype(np.float64)
    if s.shape[0] > 400_000:
        step = s.shape[0] // 400_000 + 1
        s, g = s[::step], g[::step]
    ok = np.abs(s - g).max(axis=1) < 0.12          # ignore content that really changed
    if ok.mean() < 0.5:
        rep["reason"] = "the surroundings changed too much to compare colours"
        return generated, rep
    s, g = s[ok], g[ok]
    before = float(np.abs((s - g).mean(axis=0)).max())
    gain, offset = np.ones(3), np.zeros(3)
    for c in range(3):
        var = g[:, c].var()
        k = float(np.cov(s[:, c], g[:, c], bias=True)[0, 1] / var) if var > 4e-4 else 1.0
        gain[c] = min(1.08, max(0.92, k))
        offset[c] = min(0.05, max(-0.05, s[:, c].mean() - gain[c] * g[:, c].mean()))
    abs_before = float(np.abs(s - g).mean())
    abs_after = float(np.abs(s - (g * gain + offset)).mean())
    rep.update(gain=[round(float(v), 4) for v in gain], offset=[round(float(v), 4) for v in offset],
               error_before=round(abs_before * 255, 3), error_after=round(abs_after * 255, 3))
    if before * 255 < 0.35 or abs_after > abs_before * 0.98:
        rep.update(status="matched", reason="colours already match")
        return generated, rep
    rep["status"] = "corrected"
    return np.clip(generated * gain.astype(np.float32) + offset.astype(np.float32), 0.0, 1.0), rep
