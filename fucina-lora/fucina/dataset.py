"""Import immagini, doppioni, caption su disco."""
import os
from collections import Counter

from PIL import Image, ImageOps

EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
MAX_SIDE = 2048


def list_images(folder):
    if not os.path.isdir(folder):
        return []
    return sorted(os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith(EXT))


def _dhash(img, size=16):
    g = img.convert("L").resize((size + 1, size), Image.LANCZOS)
    px = list(g.getdata())
    bits = 0
    for r in range(size):
        for c in range(size):
            bits = (bits << 1) | (px[r * (size + 1) + c] > px[r * (size + 1) + c + 1])
    return bits


def import_images(src, dst):
    """Copia le immagini in dst come PNG RGB, toglie doppioni, riduce quelle enormi."""
    os.makedirs(dst, exist_ok=True)
    existing = list_images(dst)
    hashes = []
    for p in existing:
        try:
            with Image.open(p) as im:
                hashes.append(_dhash(im))
        except Exception:
            pass
    n = len(existing)
    added, dupes, small, broken = 0, [], [], []
    for p in list_images(src):
        name = os.path.basename(p)
        try:
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im)
                if im.mode in ("RGBA", "LA", "P"):
                    im = im.convert("RGBA")
                    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
                    bg.alpha_composite(im)
                    im = bg
                im = im.convert("RGB")
        except Exception:
            broken.append(name)
            continue
        h = _dhash(im)
        if any(bin(h ^ o).count("1") <= 8 for o in hashes):
            dupes.append(name)
            continue
        hashes.append(h)
        if min(im.size) < 512:
            small.append(name)
        if max(im.size) > MAX_SIDE:
            im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        n += 1
        base = f"{n:04d}"
        im.save(os.path.join(dst, base + ".png"))
        txt = os.path.splitext(p)[0] + ".txt"
        if os.path.isfile(txt):
            with open(txt, encoding="utf-8", errors="ignore") as f:
                write_caption(os.path.join(dst, base + ".png"), f.read())
        added += 1
    return added, dupes, small, broken


def caption_path(img_path):
    return os.path.splitext(img_path)[0] + ".txt"


def read_caption(img_path):
    p = caption_path(img_path)
    if not os.path.isfile(p):
        return ""
    with open(p, encoding="utf-8") as f:
        return f.read().strip()


def write_caption(img_path, text):
    with open(caption_path(img_path), "w", encoding="utf-8") as f:
        f.write(", ".join(split_tags(text)))


def split_tags(text):
    out, seen = [], set()
    for t in text.replace("\n", ",").split(","):
        t = t.strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def tag_frequency(folder):
    c = Counter()
    for p in list_images(folder):
        c.update(split_tags(read_caption(p)))
    return c.most_common()


def bulk_edit(folder, add="", remove=""):
    add_t, rem_t = split_tags(add), set(split_tags(remove))
    n = 0
    for p in list_images(folder):
        tags = [t for t in split_tags(read_caption(p)) if t not in rem_t]
        tags = add_t + [t for t in tags if t not in add_t]
        write_caption(p, ", ".join(tags))
        n += 1
    return n
