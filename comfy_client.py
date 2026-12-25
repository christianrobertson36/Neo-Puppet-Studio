import json
import os
import uuid
import urllib.request
import urllib.parse
from comfy_workflow import build_workflow

def request(path, data=None, headers=None):
    base = os.environ.get("COMFYUI_URL", "").rstrip("/")
    if not base:
        raise RuntimeError("COMFYUI_URL is not configured")
    req = urllib.request.Request(base + path, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=60) as response:
        return response.read()

def submit(image, pose, custom=""):
    if len(image) > 20_000_000 or not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Upload a PNG smaller than 20 MB")
    name = "neo_" + uuid.uuid4().hex + ".png"
    boundary = uuid.uuid4().hex
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\nContent-Type: image/png\r\n\r\n'.encode()
            + image + f"\r\n--{boundary}--\r\n".encode())
    uploaded = json.loads(request("/upload/image", body, {"Content-Type": "multipart/form-data; boundary=" + boundary}))
    ref = "/".join(filter(None, [uploaded.get("subfolder"), uploaded["name"]]))
    graph = build_workflow(ref, pose, custom)
    return json.loads(request("/prompt", json.dumps({"prompt": graph}).encode(), {"Content-Type": "application/json"}))

def history(job):
    return json.loads(request("/history/" + urllib.parse.quote(job, safe="")))

def image(filename, subfolder=""):
    return request("/view?" + urllib.parse.urlencode({"filename": filename, "subfolder": subfolder, "type": "output"}))
