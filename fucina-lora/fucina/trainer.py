"""Preset per LoRA di stile su Illustrious/WAI e lancio di kohya sd-scripts."""
import json
import math
import os
import subprocess
import sys
import threading
import time
from collections import deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SD_SCRIPTS = os.path.join(ROOT, "sd-scripts")
if os.name == "nt":
    TRAIN_PY = os.path.join(ROOT, "venv-train", "Scripts", "python.exe")
else:
    TRAIN_PY = os.path.join(ROOT, "venv-train", "bin", "python")

PROFILES = {
    "Leggero (768px, la GPU respira)": dict(res=768, dim=16, alpha=8, batch=1, accum=1, lr=1e-4, steps=1500),
    "Bilanciato (1024px, consigliato)": dict(res=1024, dim=16, alpha=8, batch=1, accum=1, lr=1e-4, steps=2000),
    "Qualita (1024px, rank 32, piu lento)": dict(res=1024, dim=32, alpha=16, batch=1, accum=2, lr=1e-4, steps=2000),
}

DEFAULT_SAMPLE = (
    "1girl, solo, upper body, looking at viewer, smile, outdoors, cherry blossoms\n"
    "1boy, solo, full body, standing, city, night, rain\n"
    "scenery, no humans, forest, river, sunset"
)
DEFAULT_NEG = "lowres, bad anatomy, bad hands, text, error, worst quality, low quality, jpeg artifacts, signature, watermark"


def plan(n_images, profile, epochs):
    p = PROFILES[profile]
    if n_images == 0:
        return 1, 0
    per_step = p["batch"] * p["accum"]
    repeats = max(1, round(p["steps"] * per_step / (epochs * n_images)))
    total = math.ceil(n_images * repeats / p["batch"]) * epochs // p["accum"]
    return repeats, total


def _s(v):
    return json.dumps(str(v))


def write_configs(proj_dir, img_dir, n_images, cfg):
    p = PROFILES[cfg["profile"]]
    repeats, total = plan(n_images, cfg["profile"], cfg["epochs"])
    res = p["res"]
    trig = cfg["trigger"].strip()
    lines = [
        "[general]",
        "enable_bucket = true",
        f"resolution = {res}",
        f"batch_size = {p['batch']}",
        "bucket_reso_steps = 64",
        f"min_bucket_reso = {res // 2}",
        f"max_bucket_reso = {res * 2}",
        'caption_extension = ".txt"',
        "",
        "[[datasets]]",
        "[[datasets.subsets]]",
        f"image_dir = {_s(img_dir)}",
        f"num_repeats = {repeats}",
    ]
    if trig:
        lines.append(f"caption_prefix = {_s(trig + ', ')}")
    toml_path = os.path.join(proj_dir, "dataset.toml")
    with open(toml_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    neg = cfg["sample_neg"].replace("\n", " ").strip()
    prompts_path = os.path.join(proj_dir, "prompts.txt")
    with open(prompts_path, "w", encoding="utf-8") as f:
        for i, line in enumerate(l.strip() for l in cfg["sample_prompts"].splitlines()):
            if not line:
                continue
            pr = f"{trig}, {line}" if trig else line
            f.write(f"{pr} --n {neg} --w {res} --h {res} --l 6 --s 24 --d {1000 + i}\n")
    return toml_path, prompts_path, repeats, total


def build_command(proj_dir, img_dir, n_images, cfg):
    p = PROFILES[cfg["profile"]]
    toml_path, prompts_path, repeats, total = write_configs(proj_dir, img_dir, n_images, cfg)
    out_dir = os.path.join(proj_dir, "output")
    os.makedirs(out_dir, exist_ok=True)
    save_every = max(1, int(cfg["save_every"]))
    cmd = [
        TRAIN_PY, "-m", "accelerate.commands.launch",
        "--num_processes", "1", "--num_machines", "1",
        "--mixed_precision", "bf16", "--dynamo_backend", "no",
        os.path.join(SD_SCRIPTS, "sdxl_train_network.py"),
        "--pretrained_model_name_or_path", cfg["base_model"],
        "--dataset_config", toml_path,
        "--output_dir", out_dir,
        "--output_name", cfg["name"],
        "--save_model_as", "safetensors",
        "--save_precision", "fp16",
        "--network_module", "networks.lora",
        "--network_dim", str(p["dim"]),
        "--network_alpha", str(p["alpha"]),
        "--network_train_unet_only",
        "--learning_rate", str(p["lr"]),
        "--unet_lr", str(p["lr"]),
        "--optimizer_type", "AdamW8bit",
        "--lr_scheduler", "cosine",
        "--lr_warmup_steps", str(int(total * 0.05)),
        "--max_train_epochs", str(int(cfg["epochs"])),
        "--save_every_n_epochs", str(save_every),
        "--mixed_precision", "bf16",
        "--gradient_checkpointing",
        "--gradient_accumulation_steps", str(p["accum"]),
        "--cache_latents", "--cache_latents_to_disk",
        "--cache_text_encoder_outputs",
        "--sdpa", "--no_half_vae",
        "--min_snr_gamma", "5",
        "--noise_offset", "0.03",
        "--max_token_length", "225",
        "--max_data_loader_n_workers", "0",
        "--seed", "42",
    ]
    if cfg["samples"]:
        cmd += ["--sample_prompts", prompts_path, "--sample_every_n_epochs", str(save_every),
                "--sample_sampler", "euler_a"]
    return cmd, repeats, total


class Run:
    """Processo di training con log letto in un thread, cosi la GUI resta reattiva."""

    def __init__(self):
        self.proc = None
        self.lines = deque(maxlen=400)
        self.lock = threading.Lock()

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, cmd, cwd):
        self.lines.clear()
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        kw = {}
        if os.name == "nt":
            kw["creationflags"] = subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NEW_PROCESS_GROUP
        self.proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        buf = ""
        fd = self.proc.stdout
        overwrite = False
        while True:
            chunk = fd.read1(4096) if hasattr(fd, "read1") else fd.read(1)
            if not chunk:
                break
            buf += chunk.decode("utf-8", errors="replace")
            while True:
                i_n, i_r = buf.find("\n"), buf.find("\r")
                cut = min(x for x in (i_n, i_r) if x >= 0) if (i_n >= 0 or i_r >= 0) else -1
                if cut < 0:
                    break
                line, sep, buf = buf[:cut], buf[cut], buf[cut + 1:]
                with self.lock:
                    if line.strip():
                        if overwrite and self.lines:
                            self.lines[-1] = line
                        else:
                            self.lines.append(line)
                overwrite = sep == "\r"
        with self.lock:
            code = self.proc.wait()
            self.lines.append(f"--- processo terminato (codice {code}) ---")

    def tail(self, n=60):
        with self.lock:
            return "\n".join(list(self.lines)[-n:])

    def stop(self):
        if not self.running:
            return
        if os.name == "nt":
            subprocess.call(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            self.proc.terminate()
        time.sleep(1)
