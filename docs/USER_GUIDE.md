# User guide

## First edit
1. Load an image. It appears in the Mask Editor.
2. Paint the area to change and write what should change there.
3. Press **Add edit** for the next area (up to ten).
4. Press **Run** once. All edits that are switched on are done in that run.
5. Compare in *Before / After*, then find the saved PNG in `output/KoO_MultiEdit`.

## The editor
| Control | Use |
|---|---|
| Brush **B**, eraser **E** (or hold Alt), rectangle **R**, lasso **L** | paint the selected mask |
| Hand **H** (or hold Space) | move the view |
| Mouse wheel | zooms the picture after you have clicked on it, otherwise the graph |
| Ctrl+Z / Ctrl+Y | undo and redo, for painting and for the edit list |
| 1 to 9 | select an edit |
| Coloured chips | select an edit; drag to change the order |
| Switch, eye, arrows, copy, bin | on or off, show or hide the mask, move, duplicate, delete |
| Expand | grows the mask (or shrinks it, below zero) |
| Feather | softens the border, inwards only: it never reaches past the mask |
| New variation | another result for this edit only |
| Original / Fit / Large editor | hide all masks, show the whole image, work in full screen (Esc closes) |

Masks, prompts and settings are saved in the workflow. If you connect an image of another size, the editor asks
whether to fit or clear the masks. It never applies them silently.

## Which mode
**Independent Multi Edit** (recommended). Every edit starts from the original image, so edits cannot influence each
other. Where masks overlap, the later edit is on top; *Advanced > overlap* can reverse this.

**Sequential Multi Edit**. Every edit starts from the result of the one before. Use it to build on a change (first a
new sofa, then a cat on it) and **whenever masks overlap**. In Independent mode an overlapping edit does not know
about the other one: a bowl on a new marble table brings a patch of the old wooden table with it.

## Good masks and prompts
- Cover the whole object with a small margin. Parts you leave out keep their old look.
- If the new object is bigger than the old one, paint the space it needs.
- One change per mask. Name the object and the result: "Change the white cup to a matte terracotta cup."
- Keep 10 to 30 for Expand and Feather. Use more on very large images.

## Settings
| Setting | Recommended | Meaning |
|---|---|---|
| quality | Turbo | Quality takes about 4 times as long |
| detail | Auto | size at which a region is generated |
| align | on | measures and corrects shifts; if it cannot measure reliably, nothing is moved and the report says so |
| match_colour | on | small colour correction of the generated patch only |
| guide_with_mask | on | tells the model which part it may repaint; off gives more freedom and slightly more drift |
| context | 1.6 | how much of the surroundings the model sees |
| preserve_prompt | on | adds "keep everything else unchanged" and the position to your prompt |
| if_an_edit_fails | Auto | Independent: skip it and do the others. Sequential: stop and keep the finished edits |

## Repeating, stopping, correcting
Finished edits are remembered. After a stop or an error, press Run again and only the missing edits are generated.
Changing one prompt regenerates that edit only (in Sequential mode, also those after it). The memory uses up to
4 GB in `user/koo_stablepixel_multi_edit/cache` and can be deleted at any time.

## Keep the result exact
Save as **PNG**. JPEG and WebP change pixels everywhere when they are saved.
