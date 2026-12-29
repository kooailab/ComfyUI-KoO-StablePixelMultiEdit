# Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
"""KoO StablePixel Multi Edit - SenseNova Edition: surgical multi-region editing for ComfyUI."""

WEB_DIRECTORY = "./web"


async def comfy_entrypoint():
    from .koo_spm.nodes import MultiEditExtension
    return MultiEditExtension()


__all__ = ["WEB_DIRECTORY", "comfy_entrypoint"]
