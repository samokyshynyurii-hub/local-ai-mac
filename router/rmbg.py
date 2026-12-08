"""Видалення фону (BiRefNet, локально). Запуск Python-ом ComfyUI:
   comfyui/venv/bin/python router/rmbg.py вхід.png вихід.png
Результат — PNG з прозорим фоном у оригінальному розмірі."""

import os
import sys
import time

MODEL_DIR = os.path.expanduser("~/Local AI/comfyui/models/birefnet")


def main(src, dst):
    import torch
    from PIL import Image
    from torchvision import transforms
    from transformers import AutoModelForImageSegmentation

    t = time.time()
    dev = "mps" if torch.backends.mps.is_available() else "cpu"
    model = AutoModelForImageSegmentation.from_pretrained(MODEL_DIR, trust_remote_code=True, local_files_only=True)
    model.to(dev).eval().float()

    img = Image.open(src).convert("RGB")
    tf = transforms.Compose([
        transforms.Resize((1024, 1024)),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    with torch.no_grad():
        pred = model(tf(img).unsqueeze(0).to(dev))[-1].sigmoid().cpu()[0].squeeze()
    mask = transforms.ToPILImage()(pred).resize(img.size, Image.LANCZOS)
    out = img.copy()
    out.putalpha(mask)
    out.save(dst, "PNG")
    print(f"OK {time.time() - t:.1f}s")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
