"""Fucina LoRA: LoRA di stile per Illustrious / WAI SDXL, senza mal di testa."""
import json
import os
import re
import shutil
import time

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
import gradio as gr
from PIL import Image

from fucina import dataset as ds
from fucina import trainer as tr
from fucina.tagger import STYLE_TAGS, Tagger

ROOT = os.path.dirname(os.path.abspath(__file__))
PROJ_ROOT = os.path.join(ROOT, "progetti")
MODELS_DIR = os.path.join(ROOT, "modelli-tagger")
SETTINGS = os.path.join(ROOT, "impostazioni.json")
os.makedirs(PROJ_ROOT, exist_ok=True)

RUN = tr.Run()
_TAGGER = None

PROJECT_DEFAULTS = dict(
    trigger="", profile=list(tr.PROFILES)[1], epochs=10, save_every=2, samples=True,
    sample_prompts=tr.DEFAULT_SAMPLE, sample_neg=tr.DEFAULT_NEG,
)


# ---------- impostazioni e progetti ----------

def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"base_model": "", "webui_lora_dir": "", "last_project": ""}


def save_settings(**kw):
    s = load_settings()
    s.update(kw)
    with open(SETTINGS, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2, ensure_ascii=False)


def projects():
    return sorted(d for d in os.listdir(PROJ_ROOT) if os.path.isdir(os.path.join(PROJ_ROOT, d)))


def clean_name(name):
    return re.sub(r"[^A-Za-z0-9_\-]", "_", (name or "").strip()).strip("_")


def pdir(name):
    return os.path.join(PROJ_ROOT, name)


def imgdir(name):
    return os.path.join(pdir(name), "img")


def load_project(name):
    cfg = dict(PROJECT_DEFAULTS)
    try:
        with open(os.path.join(pdir(name), "progetto.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def save_project(name, **kw):
    cfg = load_project(name)
    cfg.update(kw)
    os.makedirs(pdir(name), exist_ok=True)
    with open(os.path.join(pdir(name), "progetto.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def need_project(name):
    if not name or not os.path.isdir(pdir(name)):
        raise gr.Error("Prima crea o scegli un progetto, in alto.")


# ---------- helpers UI ----------

def gallery_items(name):
    if not name:
        return []
    return [(p, os.path.basename(p)) for p in ds.list_images(imgdir(name))]


def freq_table(name):
    if not name:
        return []
    return [[t, c] for t, c in ds.tag_frequency(imgdir(name))[:80]]


def sample_images(name):
    d = os.path.join(pdir(name), "output", "sample") if name else ""
    if not d or not os.path.isdir(d):
        return []
    files = sorted((os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith(".png")),
                   key=os.path.getmtime, reverse=True)
    return files[:24]


def lora_files(name):
    d = os.path.join(pdir(name), "output") if name else ""
    if not d or not os.path.isdir(d):
        return []
    return sorted((os.path.join(d, f) for f in os.listdir(d) if f.endswith(".safetensors")),
                  key=os.path.getmtime)


def plan_text(name, profile, epochs):
    n = len(ds.list_images(imgdir(name))) if name else 0
    if n == 0:
        return "Nessuna immagine nel progetto."
    rep, total = tr.plan(n, profile, int(epochs))
    hint = ""
    if n < 20:
        hint = " Poche immagini: per uno stile ne servirebbero almeno 30, meglio 50-150 e varie nei soggetti."
    return f"**{n} immagini**, ripetute {rep} volte per epoca, {int(epochs)} epoche, circa **{total} step** in tutto.{hint}"


# ---------- azioni ----------

def on_create(new_name):
    name = clean_name(new_name)
    if not name:
        raise gr.Error("Dai un nome al progetto (lettere, numeri, _ e -).")
    os.makedirs(imgdir(name), exist_ok=True)
    if not os.path.isfile(os.path.join(pdir(name), "progetto.json")):
        save_project(name, trigger=name.lower())
    return gr.update(choices=projects(), value=name), ""


def on_select(name):
    save_settings(last_project=name or "")
    c = load_project(name) if name else dict(PROJECT_DEFAULTS)
    return (
        gallery_items(name), gallery_items(name), freq_table(name),
        c["trigger"], c["profile"], c["epochs"], c["save_every"], c["samples"],
        c["sample_prompts"], c["sample_neg"], plan_text(name, c["profile"], c["epochs"]),
        sample_images(name), lora_files(name), None, "", "",
    )


def on_import(name, folder, files):
    need_project(name)
    total = [0, [], [], []]
    sources = []
    if folder and folder.strip():
        f = folder.strip().strip('"')
        if not os.path.isdir(f):
            raise gr.Error(f"Cartella non trovata: {f}")
        sources.append(f)
    tmp = None
    if files:
        tmp = os.path.join(pdir(name), "_upload")
        os.makedirs(tmp, exist_ok=True)
        for fp in files:
            src = fp if isinstance(fp, str) else fp.name
            shutil.copy(src, os.path.join(tmp, os.path.basename(src)))
        sources.append(tmp)
    if not sources:
        raise gr.Error("Incolla il percorso di una cartella oppure trascina qui le immagini.")
    for s in sources:
        a, d, sm, b = ds.import_images(s, imgdir(name))
        total[0] += a
        total[1] += d
        total[2] += sm
        total[3] += b
    if tmp:
        shutil.rmtree(tmp, ignore_errors=True)
    msg = f"Importate **{total[0]}** immagini."
    if total[1]:
        msg += f" Saltati {len(total[1])} doppioni."
    if total[2]:
        msg += f" Attenzione, {len(total[2])} sono sotto i 512px e insegneranno anche la sfocatura: {', '.join(total[2][:10])}"
    if total[3]:
        msg += f" Illeggibili: {', '.join(total[3][:10])}"
    return msg, gallery_items(name), gallery_items(name), None


def on_delete_image(name, current):
    need_project(name)
    if not current:
        raise gr.Error("Seleziona prima un'immagine nella galleria dei tag.")
    for p in (current, ds.caption_path(current)):
        if os.path.isfile(p):
            os.remove(p)
    return gallery_items(name), gallery_items(name), freq_table(name), None, "", None


def on_tag(name, thr, drop_style, style_list, overwrite, progress=gr.Progress()):
    global _TAGGER
    need_project(name)
    imgs = ds.list_images(imgdir(name))
    if not imgs:
        raise gr.Error("Non ci sono immagini da taggare.")
    if _TAGGER is None:
        progress(0, desc="Scarico il tagger (solo la prima volta, circa 400 MB)...")
        _TAGGER = Tagger(MODELS_DIR)
    banned = set(ds.split_tags(style_list)) if drop_style else set()
    done = 0
    for p in progress.tqdm(imgs, desc="Taggo"):
        if not overwrite and ds.read_caption(p):
            continue
        with Image.open(p) as im:
            tags = _TAGGER.tag(im, threshold=thr)
        ds.write_caption(p, ", ".join(t for t in tags if t not in banned))
        done += 1
    return f"Taggate {done} immagini.", freq_table(name)


def on_pick(name, evt: gr.SelectData):
    imgs = ds.list_images(imgdir(name))
    if evt.index is None or evt.index >= len(imgs):
        return None, "", None
    p = imgs[evt.index]
    return p, ds.read_caption(p), p


def on_save_caption(name, current, text):
    if not current:
        raise gr.Error("Seleziona prima un'immagine.")
    ds.write_caption(current, text)
    return "Salvato.", freq_table(name)


def on_bulk(name, add, remove):
    need_project(name)
    n = ds.bulk_edit(imgdir(name), add, remove)
    return f"Modificate {n} caption.", freq_table(name), "", ""


def on_plan(name, profile, epochs):
    return plan_text(name, profile, epochs)


def on_start(name, base_model, trigger, profile, epochs, save_every, samples, prompts, neg):
    need_project(name)
    base_model = (base_model or "").strip().strip('"')
    if not os.path.isfile(base_model):
        raise gr.Error("Indica il percorso completo del modello base, il file .safetensors.")
    if not os.path.isfile(tr.TRAIN_PY):
        raise gr.Error("Ambiente di training non trovato: lancia prima installa.bat.")
    if RUN.running:
        raise gr.Error("C'e gia un allenamento in corso.")
    imgs = ds.list_images(imgdir(name))
    if not imgs:
        raise gr.Error("Il progetto non ha immagini.")
    missing = [os.path.basename(p) for p in imgs if not ds.read_caption(p)]
    if missing:
        raise gr.Error(f"{len(missing)} immagini senza caption: passa dal tab Tag prima di allenare.")
    save_settings(base_model=base_model)
    cfg = dict(name=name, base_model=base_model, trigger=trigger, profile=profile, epochs=int(epochs),
               save_every=int(save_every), samples=samples, sample_prompts=prompts, sample_neg=neg)
    save_project(name, **{k: v for k, v in cfg.items() if k not in ("name", "base_model")})
    cmd, rep, total = tr.build_command(pdir(name), imgdir(name), len(imgs), cfg)
    with open(os.path.join(pdir(name), "comando.txt"), "w", encoding="utf-8") as f:
        f.write(" ".join(f'"{c}"' if " " in c else c for c in cmd))
    RUN.start(cmd, tr.SD_SCRIPTS)
    yield "Avvio... il primo giro mette in cache immagini e testi, ci vuole qualche minuto.", [], []
    while RUN.running:
        time.sleep(2)
        yield RUN.tail(), sample_images(name), lora_files(name)
    yield RUN.tail(), sample_images(name), lora_files(name)


def on_stop():
    RUN.stop()
    return RUN.tail() + "\n--- fermato a mano ---"


def on_open_output(name):
    need_project(name)
    d = os.path.join(pdir(name), "output")
    os.makedirs(d, exist_ok=True)
    if os.name == "nt":
        os.startfile(d)
    return f"Cartella: {d}"


def on_copy(name, webui_dir, picked):
    need_project(name)
    webui_dir = (webui_dir or "").strip().strip('"')
    if not os.path.isdir(webui_dir):
        raise gr.Error("Cartella LoRA della WebUI non trovata.")
    save_settings(webui_lora_dir=webui_dir)
    files = lora_files(name)
    src = picked if picked else (files[-1] if files else None)
    if not src:
        raise gr.Error("Nessun LoRA ancora salvato.")
    shutil.copy(src, webui_dir)
    return f"Copiato {os.path.basename(src)} in {webui_dir}"


# ---------- interfaccia ----------

CSS = """
.gradio-container {max-width: 1280px !important}
#log textarea {font-family: Consolas, monospace; font-size: 12px}
.bigbtn {min-height: 52px !important; font-size: 17px !important}
"""


def build():
    st = load_settings()
    last = st.get("last_project") if st.get("last_project") in projects() else None
    c0 = load_project(last) if last else dict(PROJECT_DEFAULTS)
    with gr.Blocks(title="Fucina LoRA", css=CSS, theme=gr.themes.Soft(primary_hue="orange")) as ui:
        current = gr.State(None)
        gr.Markdown("## Fucina LoRA\nLoRA di stile per Illustrious e WAI SDXL. Quattro passi: progetto, immagini, tag, allena.")
        with gr.Row():
            proj = gr.Dropdown(projects(), value=last, label="Progetto", scale=3)
            new_name = gr.Textbox(label="Nuovo progetto", placeholder="es. acquerello_cupo", scale=3)
            btn_new = gr.Button("Crea", scale=1, elem_classes="bigbtn")

        with gr.Tabs():
            with gr.Tab("1. Immagini"):
                with gr.Row():
                    with gr.Column(scale=1):
                        folder = gr.Textbox(label="Cartella con le immagini (incolla il percorso)",
                                            placeholder=r"C:\Users\te\Immagini\stile")
                        up = gr.File(label="...oppure trascinale qui", file_count="multiple",
                                     file_types=["image", ".txt"])
                        btn_imp = gr.Button("Importa", variant="primary", elem_classes="bigbtn")
                        imp_msg = gr.Markdown()
                        gr.Markdown("Per uno stile servono immagini varie nei soggetti e coerenti nel tratto: "
                                    "personaggi, paesaggi, oggetti, inquadrature diverse. Se sono tutte la stessa "
                                    "ragazza, il LoRA impara la ragazza.")
                    with gr.Column(scale=2):
                        gal1 = gr.Gallery(gallery_items(last), label="Dataset", columns=6, height=560,
                                          allow_preview=False)

            with gr.Tab("2. Tag"):
                with gr.Row():
                    with gr.Column(scale=1):
                        thr = gr.Slider(0.2, 0.7, value=0.35, step=0.05, label="Soglia del tagger",
                                        info="Piu bassa, piu tag. 0.35 va bene quasi sempre.")
                        drop_style = gr.Checkbox(True, label="Togli i tag che descrivono lo stile")
                        style_list = gr.Textbox(", ".join(STYLE_TAGS), lines=4, label="Tag di stile da togliere")
                        overwrite = gr.Checkbox(False, label="Riscrivi anche le caption che esistono gia")
                        btn_tag = gr.Button("Tagga tutto", variant="primary", elem_classes="bigbtn")
                        tag_msg = gr.Markdown()
                        gr.Markdown("**Modifica di massa**")
                        add_t = gr.Textbox(label="Aggiungi a tutte (in testa)")
                        rem_t = gr.Textbox(label="Togli da tutte")
                        btn_bulk = gr.Button("Applica")
                        freq = gr.Dataframe(freq_table(last), headers=["tag", "quante"],
                                            label="Tag piu frequenti", height=300, interactive=False)
                    with gr.Column(scale=2):
                        gal2 = gr.Gallery(gallery_items(last), label="Clicca un'immagine per vederne i tag",
                                          columns=6, height=330, allow_preview=False)
                        with gr.Row():
                            prev = gr.Image(label="Selezionata", height=320, interactive=False)
                            with gr.Column():
                                cap = gr.Textbox(label="Caption", lines=9)
                                with gr.Row():
                                    btn_cap = gr.Button("Salva caption", variant="primary")
                                    btn_del = gr.Button("Elimina immagine", variant="stop")
                                cap_msg = gr.Markdown()

            with gr.Tab("3. Allena"):
                with gr.Row():
                    with gr.Column(scale=1):
                        base = gr.Textbox(st.get("base_model", ""), label="Modello base (.safetensors)",
                                          placeholder=r"C:\...\models\Stable-diffusion\waiIllustriousSDXL_v170.safetensors")
                        trig = gr.Textbox(c0["trigger"], label="Trigger word",
                                          info="Parola inventata che richiama lo stile, es. 'stl_acquerello'.")
                        prof = gr.Radio(list(tr.PROFILES), value=c0["profile"], label="Profilo")
                        epochs = gr.Slider(4, 20, value=c0["epochs"], step=1, label="Epoche")
                        save_every = gr.Slider(1, 5, value=c0["save_every"], step=1,
                                               label="Salva un LoRA (e le anteprime) ogni N epoche")
                        plan_md = gr.Markdown(plan_text(last, c0["profile"], c0["epochs"]))
                        with gr.Accordion("Anteprime durante l'allenamento", open=False):
                            samples = gr.Checkbox(c0["samples"], label="Genera anteprime")
                            sp = gr.Textbox(c0["sample_prompts"], lines=4, label="Prompt (uno per riga, la trigger va da sola)")
                            sn = gr.Textbox(c0["sample_neg"], lines=2, label="Negativo")
                        with gr.Row():
                            btn_go = gr.Button("Avvia", variant="primary", elem_classes="bigbtn")
                            btn_stop = gr.Button("Ferma", variant="stop", elem_classes="bigbtn")
                    with gr.Column(scale=2):
                        log = gr.Textbox(label="Log", lines=16, max_lines=16, autoscroll=True, elem_id="log")
                        samp = gr.Gallery(sample_images(last), label="Anteprime (le piu recenti per prime)",
                                          columns=4, height=330)
                        outs = gr.File(lora_files(last), label="LoRA salvati", file_count="multiple",
                                       interactive=False)
                        with gr.Row():
                            webui = gr.Textbox(st.get("webui_lora_dir", ""), label="Cartella LoRA della WebUI",
                                               placeholder=r"C:\...\models\Lora", scale=3)
                            pick = gr.Dropdown([], label="Quale copiare (vuoto = l'ultimo)", scale=2,
                                               allow_custom_value=True)
                        with gr.Row():
                            btn_copy = gr.Button("Copia nella WebUI")
                            btn_open = gr.Button("Apri cartella output")
                        out_msg = gr.Markdown()

        # eventi
        btn_new.click(on_create, new_name, [proj, new_name])
        proj.change(on_select, proj, [gal1, gal2, freq, trig, prof, epochs, save_every, samples, sp, sn,
                                      plan_md, samp, outs, prev, cap, imp_msg])
        btn_imp.click(on_import, [proj, folder, up], [imp_msg, gal1, gal2, up]).then(
            on_plan, [proj, prof, epochs], plan_md)
        btn_tag.click(on_tag, [proj, thr, drop_style, style_list, overwrite], [tag_msg, freq])
        gal2.select(on_pick, proj, [prev, cap, current])
        btn_cap.click(on_save_caption, [proj, current, cap], [cap_msg, freq])
        btn_del.click(on_delete_image, [proj, current], [gal1, gal2, freq, prev, cap, current]).then(
            on_plan, [proj, prof, epochs], plan_md)
        btn_bulk.click(on_bulk, [proj, add_t, rem_t], [tag_msg, freq, add_t, rem_t])
        for comp in (prof, epochs):
            comp.change(on_plan, [proj, prof, epochs], plan_md)
        go = btn_go.click(on_start, [proj, base, trig, prof, epochs, save_every, samples, sp, sn], [log, samp, outs])
        go.then(lambda n: gr.update(choices=[os.path.basename(f) for f in lora_files(n)]), proj, pick)
        btn_stop.click(on_stop, None, log)
        btn_open.click(on_open_output, proj, out_msg)
        btn_copy.click(lambda n, w, p: on_copy(n, w, os.path.join(pdir(n), "output", p) if p else None),
                       [proj, webui, pick], out_msg)
        outs.change(lambda n: gr.update(choices=[os.path.basename(f) for f in lora_files(n)]), proj, pick)
    return ui


if __name__ == "__main__":
    build().queue().launch(inbrowser=True, server_name="127.0.0.1", server_port=7861)
