# Known limitations

1. **"Outside the masks" means outside the painted mask plus Expand.** Inside it, the region is generated again and differs.
2. **Exactness needs a lossless file.** Save as PNG: JPEG and WebP change pixels when they are saved. Input with 16 bits
   per channel was not tested.
3. **Overlapping masks in Independent mode** can show pieces of the original scene. The report warns you. Use Sequential.
4. **Incomplete masks leave remains.** Parts of an object outside the mask keep their old look.
5. **Shadows and reflections outside a mask do not follow the edit.** Include them in the mask.
6. **Regions above about 4 megapixels** are generated smaller and enlarged. The report gives the percentage.
7. **The generated content depends on SenseNova.** It can misread a prompt. Try *New variation* or a more precise prompt.
8. **Plain surroundings cannot be measured for shifts.** Such an edit is left unmoved and the report says so.
9. **Tested on one computer:** Windows 11, RTX 4070 SUPER 12 GB, 64 GB RAM. There is no built-in limit for larger
   cards, but none was tested. Neither were less RAM, AMD, Intel, Linux or macOS.
10. **Only the INT8 checkpoint was tested,** not the larger BF16 one.
