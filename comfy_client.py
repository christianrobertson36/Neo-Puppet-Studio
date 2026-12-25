import json
import os
import uuid
import urllib.request
import urllib.parse
from comfy_workflow import build_workflow, VIEW_PRESETS

def request(path, data=None, headers=None):
    base = os.environ.get("COMFYUI_URL", "").rstrip("/")
    if not base:
        raise RuntimeError("COMFYUI_URL is not configured")
    req = urllib.request.Request(base + path, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=60) as response:
        return response.read()

def upload_image(image):
    if len(image) > 20_000_000 or not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Upload a PNG smaller than 20 MB")
    name = "neo_" + uuid.uuid4().hex + ".png"
    boundary = uuid.uuid4().hex
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\nContent-Type: image/png\r\n\r\n'.encode()
            + image + f"\r\n--{boundary}--\r\n".encode())
    uploaded = json.loads(request("/upload/image", body, {"Content-Type": "multipart/form-data; boundary=" + boundary}))
    ref = "/".join(filter(None, [uploaded.get("subfolder"), uploaded["name"]]))
    return ref

def queue(graph):
    result=json.loads(request("/prompt", json.dumps({"prompt": graph}).encode(), {"Content-Type": "application/json"}))
    if not result.get("prompt_id"):
        raise RuntimeError("ComfyUI did not return a prompt ID")
    return result

def submit(image, pose, custom=""):
    ref=upload_image(image)
    return queue(pose_graph(ref) if pose=="rig" else build_workflow(ref,pose,custom))

def submit_views(image):
    ref=upload_image(image)
    # ComfyUI manages the queue; there is no simultaneous GPU model load.
    # Keep accepting other views if an individual submission fails.
    results=[]
    for key,(label,_) in VIEW_PRESETS.items():
        item={"view":key,"label":label}
        try: item["prompt_id"]=queue(build_workflow(ref,key))["prompt_id"]
        except (RuntimeError,OSError,ValueError):item["error"]="Could not queue this view. Check ComfyUI and retry individually."
        results.append(item)
    return {"views":results}

def history(job):
    return json.loads(request("/history/" + urllib.parse.quote(job, safe="")))

def image(filename, subfolder=""):
    return request("/view?" + urllib.parse.urlencode({"filename": filename, "subfolder": subfolder, "type": "output"}))

def pose_graph(ref):
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "sdpose_wholebody_fp16.safetensors"}},
        "2": {"class_type": "LoadImage", "inputs": {"image": ref}},
        "3": {"class_type": "SDPoseKeypointExtractor", "inputs": {"model": ["1", 0], "vae": ["1", 2], "image": ["2", 0], "batch_size": 1}},
        "4": {"class_type": "SDPoseDrawKeypoints", "inputs": {"keypoints": ["3", 0], "draw_body": True, "draw_hands": True, "draw_face": True, "draw_feet": True, "draw_head": True, "stick_width": 4, "face_point_size": 3, "score_threshold": 0.3}},
        "5": {"class_type": "SaveImage", "inputs": {"images": ["4", 0], "filename_prefix": "NeoPuppet/pose"}}
    }

