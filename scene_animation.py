"""Draft (Wan2.2 TI2V-5B) / Final (Wan2.2 I2V-A14B + Lightning) scene animation.

Queues image-to-video jobs on local ComfyUI, polls, downloads the clip into
Scenes/. Optional RIFE x2 interpolation (native FrameInterpolate node) and
upscale to 1080x1920 in-graph. Server does the work; no paid credits.
"""
import json, re, threading, time, uuid
from pathlib import Path
import comfy_client

PRESETS = {
    "draft": {"model": "wan2.2_ti2v_5B_fp16.safetensors", "width": 544, "height": 960,
              "length": 81, "steps": 20, "cfg": 5.0, "shift": 8.0, "fps": 24.0},
    "final": {"width": 544, "height": 960, "length": 81, "steps": 8, "cfg": 1.0,
              "shift": 5.0, "fps": 24.0,
              "high": "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors",
              "low": "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors",
              "lora_high": "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors",
              "lora_low": "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors"},
}
NEGATIVE = ("floating, floaty, morphing, melting, extra hands, extra arms, "
            "deformed, blurry, low quality, static, watermark, Santa hat")
SAFE_ASSET = re.compile(r"^(Assets|Scenes)/[A-Za-z0-9_-]{1,80}\.png$")
SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,60}$")


def _finish(graph, images, fps, rife, upscale, prefix, start_id):
    """Append optional RIFE x2 + upscale + CreateVideo/SaveVideo. Returns graph."""
    nid = start_id
    if rife:
        graph[str(nid)] = {"class_type": "FrameInterpolationModelLoader",
                           "inputs": {"model_name": "rife_v4.26.safetensors"}}
        graph[str(nid + 1)] = {"class_type": "FrameInterpolate",
                               "inputs": {"interp_model": [str(nid), 0],
                                          "images": images, "multiplier": 2}}
        images, fps, nid = [str(nid + 1), 0], fps * 2, nid + 2
    if upscale:
        graph[str(nid)] = {"class_type": "ImageScale",
                           "inputs": {"image": images, "upscale_method": "lanczos",
                                      "width": 1080, "height": 1920, "crop": "center"}}
        images, nid = [str(nid), 0], nid + 1
    graph[str(nid)] = {"class_type": "CreateVideo", "inputs": {"images": images, "fps": fps}}
    graph[str(nid + 1)] = {"class_type": "SaveVideo",
                           "inputs": {"video": [str(nid), 0], "filename_prefix": prefix,
                                      "format": "auto", "codec": "auto"}}
    return graph


def build_draft_graph(ref, prompt, prefix, rife=False, upscale=False, seed=42):
    p = PRESETS["draft"]
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": p["model"], "weight_dtype": "fp8_e4m3fn"}},
        "2": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["1", 0], "shift": p["shift"]}},
        "3": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan"}},
        "4": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["3", 0], "text": prompt}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["3", 0], "text": NEGATIVE}},
        "7": {"class_type": "LoadImage", "inputs": {"image": ref}},
        "8": {"class_type": "Wan22ImageToVideoLatent", "inputs": {"vae": ["4", 0], "width": p["width"],
              "height": p["height"], "length": p["length"], "batch_size": 1, "start_image": ["7", 0]}},
        "9": {"class_type": "KSampler", "inputs": {"model": ["2", 0], "positive": ["5", 0], "negative": ["6", 0],
              "latent_image": ["8", 0], "seed": seed, "steps": p["steps"], "cfg": p["cfg"],
              "sampler_name": "uni_pc", "scheduler": "simple", "denoise": 1.0}},
        "10": {"class_type": "VAEDecode", "inputs": {"samples": ["9", 0], "vae": ["4", 0]}},
    }
    return _finish(g, ["10", 0], p["fps"], rife, upscale, prefix, 11)


def build_final_graph(ref, prompt, prefix, rife=False, upscale=False, seed=42, steps=None):
    p = PRESETS["final"]
    steps = steps or p["steps"]
    half = steps // 2
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": p["high"], "weight_dtype": "fp8_e4m3fn"}},
        "2": {"class_type": "UNETLoader", "inputs": {"unet_name": p["low"], "weight_dtype": "fp8_e4m3fn"}},
        "3": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": p["lora_high"], "strength_model": 1.0}},
        "4": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["2", 0], "lora_name": p["lora_low"], "strength_model": 1.0}},
        "5": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["3", 0], "shift": p["shift"]}},
        "6": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["4", 0], "shift": p["shift"]}},
        "7": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan"}},
        "8": {"class_type": "VAELoader", "inputs": {"vae_name": "wan_2.1_vae.safetensors"}},
        "9": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"}},
        "10": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["7", 0], "text": prompt}},
        "11": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["7", 0], "text": NEGATIVE}},
        "12": {"class_type": "LoadImage", "inputs": {"image": ref}},
        "13": {"class_type": "CLIPVisionEncode", "inputs": {"clip_vision": ["9", 0], "image": ["12", 0], "crop": "center"}},
        "14": {"class_type": "WanImageToVideo", "inputs": {"positive": ["10", 0], "negative": ["11", 0],
               "vae": ["8", 0], "width": p["width"], "height": p["height"], "length": p["length"],
               "batch_size": 1, "clip_vision_output": ["13", 0], "start_image": ["12", 0]}},
        "15": {"class_type": "KSamplerAdvanced", "inputs": {"model": ["5", 0], "add_noise": "enable",
               "noise_seed": seed, "steps": steps, "cfg": p["cfg"], "sampler_name": "euler",
               "scheduler": "simple", "positive": ["14", 0], "negative": ["14", 1],
               "latent_image": ["14", 2], "start_at_step": 0, "end_at_step": half,
               "return_with_leftover_noise": "enable"}},
        "16": {"class_type": "KSamplerAdvanced", "inputs": {"model": ["6", 0], "add_noise": "disable",
               "noise_seed": seed, "steps": steps, "cfg": p["cfg"], "sampler_name": "euler",
               "scheduler": "simple", "positive": ["14", 0], "negative": ["14", 1],
               "latent_image": ["15", 0], "start_at_step": half, "end_at_step": steps,
               "return_with_leftover_noise": "disable"}},
        "17": {"class_type": "VAEDecode", "inputs": {"samples": ["16", 0], "vae": ["8", 0]}},
    }
    return _finish(g, ["17", 0], p["fps"], rife, upscale, prefix, 18)


BUILDERS = {"draft": build_draft_graph, "final": build_final_graph}


class SceneAnimator:
    """Background queue: still PNG in Assets/ -> animated clip in Scenes/."""

    def __init__(self, work):
        self.work = Path(work)
        self.jobs = {}
        self.lock = threading.Lock()

    def submit(self, asset, prompt, quality="draft", name=None, rife=False,
               upscale=False, seed=42):
        if quality not in BUILDERS:
            raise ValueError("quality must be draft or final")
        if not isinstance(asset, str) or not SAFE_ASSET.fullmatch(asset):
            raise ValueError("asset must be Assets/<name>.png")
        src = self.work / asset
        if src.is_symlink() or not src.is_file():
            raise ValueError("asset not found")
        if not isinstance(prompt, str) or not 1 <= len(prompt) <= 2000:
            raise ValueError("prompt required (max 2000 chars)")
        name = name or ("scene_" + uuid.uuid4().hex[:8])
        if not SAFE_NAME.fullmatch(name):
            raise ValueError("bad scene name")
        job_id = uuid.uuid4().hex
        job = {"id": job_id, "status": "queued", "quality": quality, "name": name,
               "rife": bool(rife), "upscale": bool(upscale), "created": time.time()}
        with self.lock:
            self.jobs[job_id] = job
        threading.Thread(target=self._run, args=(job, src, prompt, seed),
                         daemon=True).start()
        return dict(job)

    def _run(self, job, src, prompt, seed):
        try:
            job["status"] = "running"
            ref = comfy_client.upload_image(src.read_bytes())
            prefix = "NeoScenes/" + job["name"]
            graph = BUILDERS[job["quality"]](ref, prompt, prefix, rife=job["rife"],
                                             upscale=job["upscale"], seed=seed)
            prompt_id = comfy_client.queue(graph)["prompt_id"]
            job["prompt_id"] = prompt_id
            deadline = time.time() + 3600
            while time.time() < deadline:
                hist = comfy_client.history(prompt_id)
                entry = hist.get(prompt_id)
                if entry:
                    status = entry.get("status", {})
                    if status.get("status_str") == "error":
                        raise RuntimeError("ComfyUI render failed")
                    for out in entry.get("outputs", {}).values():
                        for img in out.get("images", []):
                            if img.get("filename", "").endswith(".mp4"):
                                data = comfy_client.image(img["filename"],
                                                          img.get("subfolder", ""))
                                dest = self.work / "Scenes" / (job["name"] + ".mp4")
                                dest.write_bytes(data)
                                job.update(status="done", file="Scenes/" + dest.name,
                                           size=len(data), finished=time.time())
                                return
                time.sleep(5)
            raise TimeoutError("render timed out")
        except Exception as exc:  # surfaced via status endpoint
            job.update(status="error", error=str(exc)[:300])

    def status(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
            return dict(job) if job else None

    def list(self):
        with self.lock:
            return [dict(j) for j in sorted(self.jobs.values(),
                                             key=lambda j: -j["created"])]
