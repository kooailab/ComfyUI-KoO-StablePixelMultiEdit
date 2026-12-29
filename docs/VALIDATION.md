# Validation of 1.0.0

28 December 2026. Windows 11, RTX 4070 SUPER 12 GB, 64 GB RAM, SenseNova U1.6 8B INT8 with the 8-step LoRA (Turbo).
All times and memory figures come from real generations. "Changed" compares the saved PNG with the original, outside the
painted masks plus their expansion, with a script that does not use the product's own check.

## Release package in a clean ComfyUI 0.50.0
Official Windows portable, no other custom nodes. Copy A was installed with KoO Setup 2.0.4, copy B by hand with the guide.

| Test | Edits | Time | Peak GPU, whole card | Pixels checked outside | Changed |
|---|---|---|---|---|---|
| House, 2720 x 1536 (A / B) | 1 | 8.9 s / 8.8 s | 11.5 GB | 4,102,612 | 0 |
| Interior, 2560 x 1664 (A / B) | 5 | 28.3 s / 28.1 s | 11.6 GB | 3,674,988 | 0 |
| Overlapping masks, both modes (A) | 2 | 14.7 s | 11.6 GB | 4,127,049 | 0 |
| House without *guide_with_mask* (B) | 3 | 15.6 s | 11.5 GB | 3,795,574 | 0 |
| Rotated JPEG, 1360 x 768 (B) | 1 | not measured | not measured | 1,020,992 | 0 |
| Large picture, 7680 x 4336 (B) | 3 | 52.0 s | 11.7 GB | 29,903,318 | 0 |

- The single edits include loading the model from a fast SSD.
- ComfyUI used up to 4.4 GB of RAM, and 10.4 GB with the large picture.

## Same code on ComfyUI 0.48.2
12 runs with 1 to 10 edits, both modes, overlapping masks, two photographs, a product picture and a portrait: 0 pixels
changed outside the masks in every run. Ten edits (one of them reused) took 61 s.

The mask editor was tested in a browser: brush, eraser, rectangle, lasso, Alt, Shift, Esc, undo, redo, moving the view, large
view. Masks and prompts were identical after saving, reloading the page and opening the workflow again.

## Installation
| Test | KoO Setup 2.0.4 | KoO ComfyUI Manager 3.2.0 |
|---|---|---|
| Install, repair, update, uninstall | passed | passed |
| Rollback after a failed install, a failed update and a finished update | passed | passed |
| Existing model files reused | passed | passed |
| Altered package refused | passed | passed |

The Managers install OpenCV 4.13 and pip currently installs 5.1. Both were tested.

Not tested: other graphics cards, less RAM, AMD, Intel, Linux, macOS. See the known limitations.
