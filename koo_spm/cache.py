# Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
"""Finished generations on disk, so an interrupted or repeated run only generates what is missing.

A key is the hash of everything that enters the model (crop pixels, region, prompt, seed, model, settings), so
a changed edit can never pick up an old picture, and unchanged edits are reused in both modes. Changing only
feathering, alignment, colour matching, priority or the on/off switches needs no new generation.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile

import numpy as np
import torch


class GenerationCache:
    def __init__(self, root: str, limit_mb: int = 4096):
        self.root, self.limit = root, int(limit_mb) * 1024 * 1024

    @staticmethod
    def key(crop: torch.Tensor, region: torch.Tensor | None, doc: dict) -> str:
        h = hashlib.sha256(json.dumps([list(crop.shape), doc], sort_keys=True).encode())
        h.update(crop.contiguous().numpy().tobytes())
        if region is not None:
            h.update(region.contiguous().numpy().tobytes())
        return h.hexdigest()

    def _path(self, key):
        return os.path.join(self.root, key + ".npy")

    @staticmethod
    def quantize(image: torch.Tensor) -> np.ndarray:
        """16 bit, applied to fresh results too: a reused generation is identical to a new one."""
        return np.rint(image.numpy() * 65535.0).astype(np.uint16)

    @staticmethod
    def restore(stored: np.ndarray) -> np.ndarray:
        return stored.astype(np.float32) / 65535.0

    def load(self, key):
        p = self._path(key)
        try:
            a = np.load(p, allow_pickle=False)
            os.utime(p)
            return a
        except (OSError, ValueError, EOFError):
            return None

    def save(self, key, stored: np.ndarray):
        if self.limit <= 0:
            return
        try:
            os.makedirs(self.root, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.root, suffix=".tmp")
            with os.fdopen(fd, "wb") as f:
                np.save(f, stored)
            os.replace(tmp, self._path(key))
            self._trim(key)
        except OSError as exc:      # a full disk must not lose the edit
            print(f"[KoO StablePixel Multi Edit] result not cached: {exc}")

    def _trim(self, keep):
        files = []
        with os.scandir(self.root) as it:
            for e in it:
                if e.name.endswith(".npy"):
                    st = e.stat()
                    files.append((st.st_mtime, st.st_size, e.path))
        total = sum(f[1] for f in files)
        for _, size, path in sorted(files):
            if total <= self.limit:
                break
            if path != self._path(keep):
                try:
                    os.remove(path)
                    total -= size
                except OSError:
                    pass
