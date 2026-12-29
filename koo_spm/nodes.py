# Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
"""ComfyUI nodes: mask editor, SenseNova model, Multi Edit, preview and info."""

from __future__ import annotations

import json
import os

import numpy as np
import torch

import folder_paths
from comfy_api.latest import ComfyExtension, io

from . import engine, masks, state
from . import sensenova as sn
from .cache import GenerationCache

CATEGORY = "KoO Tools/StablePixel Multi Edit"
CACHE_ROOT = os.path.join(folder_paths.get_user_directory(), "koo_stablepixel_multi_edit", "cache")
CACHE_LIMIT_MB = int(os.environ.get("KOO_SPM_CACHE_MB", "4096") or 0)

EditsType = io.Custom("KOO_MULTI_EDITS")
ModelType = io.Custom("KOO_SENSENOVA")
ResultType = io.Custom("KOO_MULTI_RESULT")


def _temp_png(image: torch.Tensor, name: str) -> dict:
    """Lossless full-size PNG for the node's own view."""
    from PIL import Image
    arr = np.clip(255.0 * image[0, ..., :3].cpu().numpy(), 0, 255).astype(np.uint8)
    folder = folder_paths.get_temp_directory()
    os.makedirs(folder, exist_ok=True)
    Image.fromarray(arr).save(os.path.join(folder, name), compress_level=1)
    return {"filename": name, "subfolder": "", "type": "temp"}


def _tag(image: torch.Tensor) -> str:
    import hashlib
    return hashlib.sha256(image.cpu().contiguous().numpy().tobytes()).hexdigest()[:16]


def _pick(names, wanted, needle):
    if wanted in names:
        return wanted
    return next((n for n in names if needle in n.lower()), wanted)


class KoOSPMMaskEditor(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="KoOSPMMaskEditor", display_name="KoO Multi Edit Mask Editor", category=CATEGORY,
            description="Paint up to 10 masks on one image and give each its own prompt.",
            inputs=[
                io.Image.Input("image"),
                io.String.Input("edits", default="", multiline=False, socketless=True, extra_dict={"hidden": True},
                                tooltip="Written by the editor: masks, prompts and settings, saved inside the workflow."),
            ],
            outputs=[EditsType.Output("edits_out", display_name="edits"),
                     io.Mask.Output("masks", display_name="masks", tooltip="One mask per enabled edit, after expansion and feathering.")],
            hidden=[io.Hidden.unique_id],
        )

    @classmethod
    def execute(cls, image, edits="") -> io.NodeOutput:
        es = state.parse(edits, image)
        W, H = es.size
        out = []
        for e in es.edits:
            if e.enabled:
                rm = masks.build(e.mask, e.expand, e.feather)
                if rm is not None:
                    out.append(torch.from_numpy(rm.on(rm.alpha, (0, 0, W, H))))
        stack = torch.stack(out) if out else torch.zeros((1, H, W))
        preview = _temp_png(image, f"koo_spm_src_{_tag(image)}.png")
        return io.NodeOutput(es, stack, ui={"koo_spm_source": [dict(preview, width=W, height=H)]})


class KoOSPMSenseNova(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        ckpts = folder_paths.get_filename_list("checkpoints")
        loras = folder_paths.get_filename_list("loras")
        ck, lo = _pick(ckpts, sn.CHECKPOINT_HINT, "sensenova"), _pick(loras, sn.LORA_HINT, "sensenova")
        return io.Schema(
            node_id="KoOSPMSenseNova", display_name="KoO SenseNova U1.6 Model", category=CATEGORY,
            description="Loads SenseNova U1.6 once for all edits.",
            inputs=[
                io.Combo.Input("checkpoint", options=ckpts if ck in ckpts else [ck] + ckpts, default=ck),
                io.Combo.Input("quality", options=list(sn.PRESETS), default=sn.TURBO,
                               tooltip="Turbo: 8 steps with the official 8-step LoRA. Quality: 50 steps, about 4 times slower."),
                io.Combo.Input("turbo_lora", options=loras if lo in loras else [lo] + loras, default=lo, advanced=True),
                io.Int.Input("steps", default=0, min=0, max=100, advanced=True, tooltip="0 = from the quality setting"),
                io.Float.Input("cfg", default=0.0, min=0.0, max=10.0, step=0.1, advanced=True, tooltip="0 = from the quality setting"),
            ],
            outputs=[ModelType.Output("sensenova")],
        )

    @classmethod
    def execute(cls, checkpoint, quality, turbo_lora, steps, cfg) -> io.NodeOutput:
        missing = [n for f, n in (("checkpoints", checkpoint), ("loras", turbo_lora)) if not folder_paths.get_full_path(f, n)
                   and (f == "checkpoints" or sn.PRESETS[quality]["lora"])]
        if missing:
            raise FileNotFoundError(f"Missing model file: {', '.join(missing)}. Download it from {sn.SOURCE_URL} "
                                    "(checkpoints -> models/checkpoints, loras -> models/loras).")
        return io.NodeOutput(sn.SenseNovaBackend(checkpoint, quality, turbo_lora, steps, cfg))


class KoOSPMMultiEdit(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        d = engine.Settings()
        adv = {"advanced": True}
        return io.Schema(
            node_id="KoOSPMMultiEdit", display_name="KoO StablePixel Multi Edit", category=CATEGORY,
            description="Runs all enabled edits in one go and changes only the pixels inside their masks.",
            inputs=[
                EditsType.Input("edits"),
                ModelType.Input("sensenova"),
                io.Combo.Input("mode", options=list(engine.MODES), default=d.mode,
                               tooltip="Independent: every edit starts from the original image (least drift). "
                                       "Sequential: every edit starts from the result of the edit before it."),
                io.Int.Input("seed", default=d.seed, min=0, max=2 ** 53 - 1, control_after_generate=io.ControlAfterGenerate.fixed),
                io.Combo.Input("detail", options=list(engine.DETAIL), default=d.detail,
                               tooltip="Size each region is generated at. Auto follows the size of the region. The final image always keeps its own size."),
                io.Boolean.Input("align", default=d.align, tooltip="Measure and correct pixel shift. Never applied when it is not reliable.", **adv),
                io.Boolean.Input("match_colour", default=d.match_colour, tooltip="Correct small colour and brightness drift inside each edit.", **adv),
                io.Boolean.Input("guide_with_mask", default=d.guide,
                                 tooltip="On: the model may repaint only the masked region. Off: it repaints the whole crop, "
                                         "which allows larger changes but drifts more.", **adv),
                io.Combo.Input("overlap", options=[engine.LATER_ON_TOP, engine.EARLIER_ON_TOP], default=d.overlap,
                               tooltip="Independent mode: which edit is visible where masks overlap. Sequential always builds on top.", **adv),
                io.Float.Input("context", default=d.context, min=1.0, max=4.0, step=0.1,
                               tooltip="How much surrounding scene the model sees, relative to the mask.", **adv),
                io.Boolean.Input("preserve_prompt", default=d.preserve_prompt,
                                 tooltip="Tells the model where the masked region is and asks it to keep the rest unchanged.", **adv),
                io.Combo.Input("if_an_edit_fails", options=list(engine.ON_ERROR), default=d.on_error,
                               tooltip="Auto: Independent skips the failed edit, Sequential stops and keeps the finished ones.", **adv),
            ],
            outputs=[io.Image.Output("image"), ResultType.Output("result")],
            hidden=[io.Hidden.unique_id],
        )

    @classmethod
    def execute(cls, edits, sensenova, mode, seed, detail, align, match_colour, guide_with_mask, overlap, context,
                preserve_prompt, if_an_edit_fails) -> io.NodeOutput:
        import comfy.model_management as mm
        uid = cls.hidden.unique_id

        def say(text):
            try:
                from server import PromptServer
                PromptServer.instance.send_progress_text(text, uid)
            except Exception:
                pass
        settings = engine.Settings(mode=mode, seed=int(seed), detail=detail, align=align, match_colour=match_colour,
                                   overlap=overlap, context=float(context), guide=guide_with_mask,
                                   preserve_prompt=preserve_prompt, on_error=if_an_edit_fails)
        res = engine.run(edits, sensenova, settings, cache=GenerationCache(CACHE_ROOT, CACHE_LIMIT_MB), progress=say,
                         check_interrupt=mm.throw_exception_if_processing_interrupted, align_to=sn.ALIGN)
        c = res.report["counts"]
        say(f"{c['done']} edits done" + (f", {c['failed']} failed" if c["failed"] else "") + (f", {c['skipped']} skipped" if c["skipped"] else ""))
        return io.NodeOutput(res.image, res)


class KoOSPMPreview(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="KoOSPMPreview", display_name="KoO Before / After and Difference", category=CATEGORY,
            description="Compare the result with the original, see every changed pixel and read the report of each edit.",
            inputs=[ResultType.Input("result")],
            outputs=[io.Image.Output("difference"), io.Mask.Output("changed_area"), io.String.Output("report")],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, result) -> io.NodeOutput:
        diff = engine.difference_image(result)
        tag = _tag(result.image) + _tag(result.source)[:6]
        ui = {"koo_spm_report": [result.report],
              "koo_spm_views": [_temp_png(result.source, f"koo_spm_a_{tag}.png"), _temp_png(result.image, f"koo_spm_b_{tag}.png"),
                                _temp_png(diff, f"koo_spm_d_{tag}.png")]}
        mask = torch.from_numpy(result.written.astype(np.float32)).unsqueeze(0)
        return io.NodeOutput(diff, mask, json.dumps(result.report, indent=1), ui=ui)


class KoOSPMInfo(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="KoOSPMInfo", display_name="KoO StablePixel Info", category=CATEGORY,
                         description="How to use StablePixel Multi Edit.", inputs=[], outputs=[])

    @classmethod
    def execute(cls) -> io.NodeOutput:
        return io.NodeOutput()


class MultiEditExtension(ComfyExtension):
    async def get_node_list(self):
        return [KoOSPMMaskEditor, KoOSPMSenseNova, KoOSPMMultiEdit, KoOSPMPreview, KoOSPMInfo]
