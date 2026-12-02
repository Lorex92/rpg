"""Tagging automatico stile Danbooru con WD tagger v3 (ONNX, gira su CPU per lasciare in pace la GPU)."""
import csv
import os

import numpy as np
from PIL import Image

REPO = "SmilingWolf/wd-vit-tagger-v3"

KAOMOJI = {
    "0_0", "(o)_(o)", "+_+", "+_-", "._.", "<o>_<o>", "<|>_<|>", "=_=", ">_<", "3_3",
    "6_9", ">_o", "@_@", "^_^", "o_o", "u_u", "x_x", "|_|", "||_||",
}

# Tag che descrivono lo stile stesso: in un LoRA di stile vanno tolti,
# altrimenti lo stile finisce dentro questi tag invece che nel LoRA.
STYLE_TAGS = [
    "monochrome", "greyscale", "sketch", "lineart", "flat color", "realistic", "photorealistic",
    "traditional media", "faux traditional media", "watercolor (medium)", "oil painting (medium)",
    "painting (medium)", "acrylic paint (medium)", "marker (medium)", "colored pencil (medium)",
    "pencil (medium)", "graphite (medium)", "ink (medium)", "pastel (medium)", "gouache (medium)",
    "crayon (medium)", "chromatic aberration", "anime coloring", "cel shading", "limited palette",
    "spot color", "retro artstyle", "1980s (style)", "1990s (style)", "2000s (style)", "pixel art",
    "official art", "game cg", "3d", "blender (medium)", "partially colored", "halftone",
    "screentones", "film grain", "impressionism", "art nouveau", "ukiyo-e",
]


class Tagger:
    def __init__(self, models_dir):
        import onnxruntime as ort
        from huggingface_hub import hf_hub_download

        os.makedirs(models_dir, exist_ok=True)
        model_path = hf_hub_download(REPO, "model.onnx", cache_dir=models_dir)
        csv_path = hf_hub_download(REPO, "selected_tags.csv", cache_dir=models_dir)

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, (os.cpu_count() or 4) // 2)
        self.sess = ort.InferenceSession(model_path, sess_options=opts, providers=["CPUExecutionProvider"])
        inp = self.sess.get_inputs()[0]
        self.input_name = inp.name
        self.size = int(inp.shape[1])

        self.names, self.cats = [], []
        with open(csv_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                n = row["name"]
                self.names.append(n if n in KAOMOJI else n.replace("_", " "))
                self.cats.append(int(row["category"]))
        self.cats = np.array(self.cats)

    def _prep(self, img):
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        bg.alpha_composite(img)
        img = bg.convert("RGB")
        w, h = img.size
        s = max(w, h)
        sq = Image.new("RGB", (s, s), (255, 255, 255))
        sq.paste(img, ((s - w) // 2, (s - h) // 2))
        sq = sq.resize((self.size, self.size), Image.BICUBIC)
        arr = np.asarray(sq, dtype=np.float32)[:, :, ::-1]  # RGB -> BGR
        return np.ascontiguousarray(arr[None])

    def tag(self, img, threshold=0.35, char_threshold=0.85):
        probs = self.sess.run(None, {self.input_name: self._prep(img)})[0][0]
        keep = ((self.cats == 0) & (probs >= threshold)) | ((self.cats == 4) & (probs >= char_threshold))
        idx = np.where(keep)[0]
        idx = idx[np.argsort(-probs[idx])]
        return [self.names[i] for i in idx]
