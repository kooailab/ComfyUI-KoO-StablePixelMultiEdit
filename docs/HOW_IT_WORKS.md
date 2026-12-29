# How it works

For each enabled edit:
1. The mask is grown by *Expand*. This is the limit of what may change. *Feather* fades inwards from it.
2. A crop around the mask is taken from the original (Independent) or from the last result (Sequential) and sized
   for SenseNova (multiples of 32). The crop never reaches beyond the picture.
3. SenseNova generates the crop. The prompt also says where the change is.
4. Registration measures the remaining shift on the unchanged surroundings. A reliable shift is corrected. If the
   surroundings are plain, or the measurement is unreliable, nothing is warped and the report states it.
5. Colour is matched on the generated patch only, within a small limit.
6. The patch is blended through the mask. Pixels outside are never written.
7. After the last edit, the whole result is compared with the original outside all masks.

The final picture is never resized, colour-corrected or regenerated as a whole. One model is loaded and reused for
all edits; it is not loaded at all if every edit comes from the cache.

| File | Task |
|---|---|
| `koo_spm/engine.py` | runs the edits in order, warnings and report |
| `koo_spm/crop.py` | which part of the picture the model sees, and at what size |
| `koo_spm/masks.py` | what may change, the soft edge, what the model may repaint |
| `koo_spm/registration.py` | measures and corrects shifts and colours |
| `koo_spm/composite.py` | writes the result and checks every pixel outside the masks |
| `koo_spm/sensenova.py` | runs SenseNova through ComfyUI's own nodes |
| `koo_spm/cache.py`, `state.py`, `nodes.py` | finished edits, the saved edit list, the ComfyUI nodes |
| `web/koo_spm` | mask editor, preview and instructions |
