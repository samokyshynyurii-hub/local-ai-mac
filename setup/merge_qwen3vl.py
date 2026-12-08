"""Merges the two Qwen3-VL-4B-Instruct safetensors shards into one file — the text encoder for FLUX.3 klein in ComfyUI.
   python3 merge_qwen3vl.py <shards folder> <output .safetensors>   (standard library only)"""
import json, os, struct, sys

src_dir, out = sys.argv[1], sys.argv[2]
srcs = [os.path.join(src_dir, f) for f in ("model-00001-of-00002.safetensors", "model-00002-of-00002.safetensors")]
entries = []
for s in srcs:
    with open(s, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        h = json.loads(f.read(n))
        base = 8 + n
    for k, v in h.items():
        if k != "__metadata__":
            a, b = v["data_offsets"]
            entries.append((k, v, s, base + a, base + b))
header, off = {}, 0
for k, v, s, a, b in entries:
    header[k] = {"dtype": v["dtype"], "shape": v["shape"], "data_offsets": [off, off + (b - a)]}
    off += b - a
hb = json.dumps(header, separators=(",", ":")).encode()
hb += b" " * ((8 - len(hb) % 8) % 8)
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out + ".tmp", "wb") as o:
    o.write(struct.pack("<Q", len(hb)))
    o.write(hb)
    fh = {s: open(s, "rb") for s in srcs}
    for k, v, s, a, b in entries:
        f = fh[s]
        f.seek(a)
        left = b - a
        while left:
            chunk = f.read(min(left, 1 << 24))
            o.write(chunk)
            left -= len(chunk)
os.replace(out + ".tmp", out)
print(len(entries), "tensors,", round(os.path.getsize(out) / 1e9, 2), "GB")
