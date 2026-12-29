# Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
"""SenseNova U1.6 as the generation backend, through ComfyUI's own nodes.

The path is ComfyUI's official image-edit template: CLIP Text Encode -> Reference Images -> SenseNova
Conditioning -> KSampler (euler / simple) -> VAE Decode, with the turbo LoRA at 8 steps / CFG 1 or the base
model at 50 steps / CFG 4. One model is loaded, once, for all edits.

SenseNova works directly in pixels (no latent compression). With `guide` a noise mask
is used as well: outside the region the sampler is held on the source pixels at every step.
"""

from __future__ import annotations

import hashlib
import json
import os
import weakref
from dataclasses import dataclass

import torch

ALIGN = 32
TURBO = "Turbo (8 steps)"
QUALITY = "Quality (50 steps)"
PRESETS = {TURBO: {"steps": 8, "cfg": 1.0, "lora": True}, QUALITY: {"steps": 50, "cfg": 4.0, "lora": False}}
CHECKPOINT_HINT = "sensenova_u1.6_8b_mot_int8_convrot.safetensors"
LORA_HINT = "sensenova_u1.6_8b_mot_8step_lora_bf16.safetensors"
SOURCE_URL = "https://huggingface.co/Comfy-Org/SenseNova-U1"

_LOADED: dict = {}      # checkpoint signature -> weak references, so a settings change never reloads 17 GB


def call_node(name: str, **kwargs):
    """Run a registered ComfyUI node (V1 or V3) and return its outputs."""
    import nodes
    cls = nodes.NODE_CLASS_MAPPINGS.get(name)
    if cls is None:
        raise RuntimeError(f"ComfyUI node '{name}' is missing: SenseNova needs a newer ComfyUI")
    if hasattr(cls, "define_schema") and hasattr(cls, "execute"):
        out = cls.execute(**kwargs)
        return tuple(getattr(out, "args", out))
    out = getattr(cls(), cls.FUNCTION)(**kwargs)
    if isinstance(out, dict):
        out = out.get("result", ())
    return tuple(out)


def _file_signature(folder: str, name: str) -> str:
    import folder_paths
    path = folder_paths.get_full_path(folder, name)
    if not path:
        return name
    st = os.stat(path)
    return f"{name}:{st.st_size}:{int(st.st_mtime)}"


def _load_checkpoint(name: str):
    sig = _file_signature("checkpoints", name)
    refs = _LOADED.get(sig)
    if refs:
        alive = tuple(r() for r in refs)
        if all(o is not None for o in alive):
            return alive
    model, clip, vae = call_node("CheckpointLoaderSimple", ckpt_name=name)[:3]
    if type(getattr(model, "model", None)).__name__ != "SenseNovaU15" or clip is None:
        raise RuntimeError(f"'{name}' is not a SenseNova U1 checkpoint. Use {CHECKPOINT_HINT} from {SOURCE_URL}")
    _LOADED.clear()
    _LOADED[sig] = tuple(weakref.ref(o) for o in (model, clip, vae))
    return model, clip, vae


@dataclass
class GenerationResult:
    image: torch.Tensor      # [h,w,3] float32 CPU, the model's own final prediction for the whole crop
    seconds: dict


class SenseNovaBackend:
    """Handle passed from the model node to the Multi Edit node."""

    def __init__(self, checkpoint: str, preset: str, lora: str = LORA_HINT, steps: int = 0, cfg: float = 0.0):
        p = PRESETS[preset]
        self.checkpoint, self.preset = checkpoint, preset
        self.steps = int(steps) or p["steps"]
        self.cfg = float(cfg) or p["cfg"]
        self.lora = lora if p["lora"] else None
        self.model = None       # loaded by the first edit that really has to be generated
        self.signature = hashlib.sha256(json.dumps([
            _file_signature("checkpoints", checkpoint), _file_signature("loras", self.lora) if self.lora else None,
            self.steps, self.cfg]).encode()).hexdigest()[:24]

    def _load(self):
        if self.model is None:
            model, self.clip, self.vae = _load_checkpoint(self.checkpoint)
            if self.lora:
                self._base = model      # keeps the checkpoint reusable for other settings
                model = call_node("LoraLoaderModelOnly", model=model, lora_name=self.lora, strength_model=1.0)[0]
            self.model = model

    def describe(self) -> dict:
        return {"model": self.checkpoint, "lora": self.lora, "preset": self.preset, "steps": self.steps, "cfg": self.cfg}

    def generate(self, crop: torch.Tensor, region: torch.Tensor, prompt: str, seed: int, guide: bool) -> GenerationResult:
        """crop [1,h,w,3] in 0..1; region [1,h,w] where the model may repaint (used when guide is on)."""
        import time

        import nodes
        t0 = time.time()
        self._load()
        pos = call_node("CLIPTextEncode", clip=self.clip, text=prompt)[0]
        use_negative = abs(self.cfg - 1.0) > 1e-6
        neg = call_node("CLIPTextEncode", clip=self.clip, text="")[0] if use_negative else []
        pos, neg = call_node("HiDreamO1ReferenceImages", positive=pos, negative=neg, images={"image_1": crop})
        out = call_node("SenseNovaConditioning", conditioning=pos, negative=neg, task={"task": "image"}, max_tokens=1024,
                        clip=self.clip)
        pos, neg = out[0], out[2]
        if not use_negative:
            neg = pos            # never evaluated at CFG 1
        t1 = time.time()

        h, w = crop.shape[1], crop.shape[2]
        model = self.model
        last = {}
        if guide:
            latent = {"samples": self.vae.encode(crop[..., :3]), "noise_mask": region.reshape(1, 1, h, w).float()}
            # keep the model's own prediction for the surroundings as well: the sampler replaces it with the
            # source there, which would hide any drift from the registration
            model = model.clone()

            def keep(args):
                last["x0"] = args["denoised"].detach()
                return args["denoised"]
            model.set_model_sampler_post_cfg_function(keep)
        else:
            latent = call_node("EmptyHiDreamO1LatentImage", width=w, height=h, batch_size=1)[0]
        samples = nodes.common_ksampler(model, int(seed), self.steps, self.cfg, "euler", "simple", pos, neg, latent)[0]["samples"]
        if guide and "x0" in last:
            samples = last.pop("x0").to(samples.device, samples.dtype).reshape(samples.shape)
        image = self.vae.decode(samples)
        image = image.reshape(-1, *image.shape[-3:])[0, ..., :3].float().cpu().clamp(0, 1)
        return GenerationResult(image, {"encode": round(t1 - t0, 2), "sample": round(time.time() - t1, 2)})
