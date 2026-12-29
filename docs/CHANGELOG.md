# KoO StablePixel Multi Edit - SenseNova Edition

## 1.0.0 (28 December 2026)
First public release.

- Mask editor inside ComfyUI: up to ten edits, each with its own mask, prompt, expansion and feathering; brush, eraser,
  rectangle, lasso, undo and redo. Everything is saved in the workflow.
- Two modes: Independent (every edit starts from the original) and Sequential (every edit builds on the one before).
- SenseNova U1.6 generates only the masked regions. Results are aligned, colour-matched and blended through the mask.
- Every run compares the result with the original outside the masks and reports the number of changed pixels.
- One model is loaded for all edits. Finished edits are reused after a stop, an error or a small change.
- Before / after slider, difference map and report.

**Licence:** code GPL-3.0; workflow and documents CC BY 4.0, credit KoO.Ai.

**Requirements:** ComfyUI 0.48.2 or newer, an NVIDIA card with 12 GB, about 19 GB for the models. Tested on Windows 11 with an
RTX 4070 SUPER and 64 GB RAM. See the known limitations.
