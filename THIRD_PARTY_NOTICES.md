# Third-party components

This package contains no model files, no ComfyUI code and no Python packages. You, or KoO ComfyUI Manager on your behalf,
download them from their publishers under the publishers' licences.

| Component | Source | Licence |
|---|---|---|
| SenseNova U1.6 8B, INT8 checkpoint | https://huggingface.co/Comfy-Org/SenseNova-U1 (repackaged from https://huggingface.co/sensenova/SenseNova-U1.6-8B-MoT) | Apache-2.0 |
| SenseNova U1.6 8-step LoRA | https://huggingface.co/Comfy-Org/SenseNova-U1 (repackaged from https://huggingface.co/sensenova/SenseNova-U1.6-8B-MoT-LoRAs) | Apache-2.0 |
| ComfyUI | https://github.com/Comfy-Org/ComfyUI | GPL-3.0 |
| OpenCV (`opencv-python`) | https://pypi.org/project/opencv-python/ | Apache-2.0 (OpenCV), MIT (packaging). The wheel contains further libraries, among them FFmpeg under LGPL-2.1 |
| NumPy, SciPy | https://numpy.org, https://scipy.org | BSD-3-Clause |
| Pillow | https://python-pillow.github.io | MIT-CMU |
| psutil | https://github.com/giampaolo/psutil | BSD-3-Clause |
| PyTorch | https://pytorch.org | BSD-3-Clause |

Apache-2.0 text: https://www.apache.org/licenses/LICENSE-2.0

SenseNova is a product of SenseTime. This is an independent KoO.Ai project that uses the SenseNova models.

## Methods and earlier work
- The soft-edge preview uses the distance transform described by P. Felzenszwalb and D. Huttenlocher in "Distance Transforms
  of Sampled Functions" (2012), written anew in JavaScript.
- Earlier StablePixel workflows used the nodes of ComfyUI-Inpaint-CropAndStitch by lquesada
  (https://github.com/lquesada/ComfyUI-Inpaint-CropAndStitch, GPL-3.0). This package does not contain or need them, and its
  crop code was written separately. Thank you for the work that showed the way.
