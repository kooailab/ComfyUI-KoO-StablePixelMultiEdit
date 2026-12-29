# KoO StablePixel Multi Edit - SenseNova Edition

Up to ten edits on one image, in a single run, in ComfyUI. Each edit has its own mask and its own prompt.
[SenseNova U1.6](https://huggingface.co/sensenova/SenseNova-U1.6-8B-MoT) generates only the masked regions. Everything
outside the masks stays the original picture, pixel for pixel, and every run checks this and reports it.

![Ten edits in one run, before and after](docs/images/ten_edits.jpg)

**[Download](https://github.com/kooailab/ComfyUI-KoO-StablePixelMultiEdit/releases/latest)** the workflow, the manual ZIP or the KoO ComfyUI Manager package.

## Install

Use one of the packages on the [release page](https://github.com/kooailab/ComfyUI-KoO-StablePixelMultiEdit/releases/latest),
or install with git from the folder that contains `ComfyUI`:

```
git clone https://github.com/kooailab/ComfyUI-KoO-StablePixelMultiEdit ComfyUI/custom_nodes/ComfyUI-KoO-StablePixelMultiEdit
```

1. **Python package.** Only OpenCV is needed in addition to ComfyUI's own packages. For ComfyUI portable:
   `python_embeded\python.exe -s -m pip install "opencv-python>=4.8"`
2. **Models**, both from [Comfy-Org/SenseNova-U1](https://huggingface.co/Comfy-Org/SenseNova-U1) (Apache-2.0):

   | File | Folder | Size |
   |---|---|---|
   | [sensenova_u1.6_8b_mot_int8_convrot.safetensors](https://huggingface.co/Comfy-Org/SenseNova-U1/resolve/a1cfc9a585245692f6c258bda2488f4b492729e8/checkpoints/sensenova_u1.6_8b_mot_int8_convrot.safetensors) | `ComfyUI/models/checkpoints` | 17.6 GB |
   | [sensenova_u1.6_8b_mot_8step_lora_bf16.safetensors](https://huggingface.co/Comfy-Org/SenseNova-U1/resolve/a1cfc9a585245692f6c258bda2488f4b492729e8/loras/sensenova_u1.6_8b_mot_8step_lora_bf16.safetensors) (Turbo) | `ComfyUI/models/loras` | 0.8 GB |
3. **Restart ComfyUI** and open `example_workflows/KoO StablePixel Multi Edit - SenseNova.json`.

Requires ComfyUI 0.48.2 or newer. Tested on Windows 11 with an NVIDIA RTX 4070 SUPER (12 GB) and 64 GB RAM.

## Nodes

| Node | What it does |
|---|---|
| **KoO Multi Edit Mask Editor** | paint masks, write prompts, manage edits |
| **KoO SenseNova U1.6 Model** | checkpoint and speed: Turbo (8 steps) or Quality (50 steps) |
| **KoO StablePixel Multi Edit** | generates, aligns and composites every edit |
| **KoO Before / After and Difference** | slider, difference map, report |
| **KoO StablePixel Info** | short instructions inside the workflow |

- [User guide](docs/USER_GUIDE.md)
- [How it works](docs/HOW_IT_WORKS.md)
- [Known limitations](docs/KNOWN_LIMITATIONS.md)
- [Validation](docs/VALIDATION.md)
- [Changes](docs/CHANGELOG.md)
- [Third-party licences](THIRD_PARTY_NOTICES.md)

## Licence

Code: GPL-3.0 (`LICENSE.txt`). Workflow and documents: CC BY 4.0, credit KoO.Ai. The SenseNova models are Apache-2.0
and are not included. The names KoO and StablePixel are not licensed.
