"""Persistent automatic character turnarounds, independent of the browser."""
import hashlib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image
from io import BytesIO
import comfy_client
from comfy_workflow import VIEW_PRESETS

class CharacterViews:
    def __init__(self, root, presets=None, url_prefix="/character-views", shared_seed=False):
        self.presets = VIEW_PRESETS if presets is None else presets
        self.url_prefix = url_prefix
        self.shared_seed = shared_seed
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.running = set()

    def _folder(self, key):
        if not re.fullmatch(r"[a-f0-9]{64}", key):
            raise ValueError("Invalid character ID")
        return self.root / key

    def _write(self, path, data):
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)

    def get(self, key):
        return json.loads((self._folder(key) / "views.json").read_bytes())

    def _save(self, key, record):
        self._write(self._folder(key) / "views.json", json.dumps(record).encode())

    def list(self):
        items = []
        for path in self.root.glob("*/views.json"):
            try: items.append(self.get(path.parent.name))
            except (OSError, ValueError): continue
        return sorted(items, key=lambda r:r["created"], reverse=True)

    def create(self, data, name):
        if not 0 < len(data) <= 20_000_000:
            raise ValueError("Reference must be smaller than 20 MB")
        with Image.open(BytesIO(data)) as im:
            if im.format != "PNG" or im.width*im.height > 25_000_000:
                raise ValueError("Reference must be a PNG up to 25 megapixels")
            im.verify()
        key = hashlib.sha256(data).hexdigest()
        with self.lock:
            folder = self._folder(key)
            if not (folder / "views.json").exists():
                folder.mkdir(exist_ok=True)
                self._write(folder / "reference.png", data)
                self._save(key, {"id":key,"name":name[:100] or "Character","created":time.time(),
                    "views":[{"view":k,"label":v[0],"state":"waiting"} for k,v in self.presets.items()]})
            self._schedule(key)
            return self.get(key)

    def _schedule(self, key):
        if key in self.running: return
        if not any(v["state"] in ("waiting","queued") for v in self.get(key)["views"]): return
        self.running.add(key)
        self.pool.submit(self._run, key)

    def resume(self):
        with self.lock:
            for record in self.list(): self._schedule(record["id"])

    def retry(self, key, view, regenerate=False):
        with self.lock:
            record = self.get(key)
            row = next(v for v in record["views"] if v["view"] == view)
            if row["state"] == "error" or (regenerate and row["state"] == "ready"):
                if regenerate and row["state"] == "ready":row["attempt"]=row.get("attempt",0)+1
                row.pop("url",None)
                row.pop("prompt_id", None)
                row.pop("error", None)
                row["state"] = "waiting"
                self._save(key, record)
            self._schedule(key)
            return self.get(key)

    def file(self,key,filename):
        if filename not in {"reference.png", *(k+".png" for k in self.presets)}:
            raise ValueError("Invalid view")
        return self._folder(key)/filename

    def _change(self,key,view,**changes):
        with self.lock:
            record = self.get(key)
            next(v for v in record["views"] if v["view"]==view).update(changes)
            self._save(key,record)

    def _run(self,key):
        try:
            folder=self._folder(key)
            while True:
                record=self.get(key)
                waiting=[v for v in record["views"] if v["state"]=="waiting"]
                if waiting:
                    try:
                        ref=comfy_client.upload_image((folder/"reference.png").read_bytes())
                    except Exception:
                        for row in waiting:self._change(key,row["view"],state="error",error="ComfyUI upload failed. Retry.")
                    else:
                        for row in waiting:
                            try:
                                graph=comfy_client.build_workflow(ref,row["view"],seed=int(key[:15],16)+row.get("attempt",0) if self.shared_seed else None)
                                job=comfy_client.queue(graph)["prompt_id"]
                                self._change(key,row["view"],state="queued",prompt_id=job,submitted=time.time())
                            except Exception:self._change(key,row["view"],state="error",error="Could not queue view. Retry.")
                for row in self.get(key)["views"]:
                    if row["state"]!="queued":continue
                    view,job=row["view"],row["prompt_id"]
                    if time.time()-row.get("submitted",time.time())>3600:
                        self._change(key,view,state="error",error="Timed out. Check ComfyUI before retrying.")
                        continue
                    try:
                        history=comfy_client.history(job).get(job)
                        if not history:continue
                        status=history.get("status",{})
                        if status.get("status_str")=="error":
                            self._change(key,view,state="error",error="ComfyUI generation failed. Retry.")
                            continue
                        output=next((im for node in history.get("outputs",{}).values() for im in node.get("images",[]) if im.get("type")=="output"),None)
                        if output:
                            data=comfy_client.image(output["filename"],output.get("subfolder",""))
                            with Image.open(BytesIO(data)) as im:
                                if im.format!="PNG":raise ValueError("Expected PNG output")
                                im.verify()
                            self._write(folder/(view+".png"),data)
                            self._change(key,view,state="ready",url=self.url_prefix+"/"+key+"/"+view+".png")
                        elif status.get("completed"):
                            self._change(key,view,state="error",error="No image returned. Retry.")
                    except (OSError,ValueError,RuntimeError,KeyError):continue
                with self.lock:
                    if not any(v["state"] in ("waiting","queued") for v in self.get(key)["views"]):
                        break
                time.sleep(3)
        except Exception as exc:
            # Do not spin on a damaged manifest or an unexpected server response.
            print("[character-views] worker failed:", type(exc).__name__, flush=True)
            with self.lock:
                try:
                    record=self.get(key)
                    for row in record["views"]:
                        if row["state"] in ("waiting","queued"):
                            row.update(state="error",error="View worker failed. Retry.")
                    self._save(key,record)
                except (OSError,ValueError):pass
                self.running.discard(key)
        else:
            with self.lock:
                self.running.discard(key)
                self._schedule(key)
