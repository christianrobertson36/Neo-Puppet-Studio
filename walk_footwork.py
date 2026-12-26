"""Second-pass leg position conditioning for existing walk frames."""
import hashlib
import math
import time
from io import BytesIO
from PIL import Image, ImageChops, ImageDraw
from character_views import CharacterViews
import comfy_client

# Each tuple gives heel x offset, heel elevation and toe elevation, in body heights.
# A dancer's near and far leg alternate stance and swing.
PHASES = (
    (( .14, .000, .045),(-.15,.056,.000)),
    (( .085,.000, .000),(-.12,.090,.050)),
    (( .0,  .000, .000),( .012,.095,.070)),
    ((-.105,.055, .000),( .13,.075,.100)),
    ((-.15, .056, .000),( .14,.000,.045)),
    ((-.12, .090, .050),( .085,.000,.000)),
    (( .012,.095, .070),( .0,  .000,.000)),
    (( .13, .075, .100),(-.105,.055,.000)),
)

def leg_guide(source, phase):
    """Render a two-bone positional guide, separate from the character art."""
    with Image.open(BytesIO(source)) as original:
        art=Image.new("RGB",original.size,"white")
        rgba=original.convert("RGBA")
        art.paste(rgba,mask=rgba.getchannel("A"))
    # White-background segmentation supplies approximate scale and ground.
    delta=ImageChops.difference(art,Image.new("RGB",art.size,"white"))
    mask=delta.convert("L").point(lambda p:255 if p>30 else 0)
    box=mask.getbbox() or (int(art.width*.25),int(art.height*.05),int(art.width*.75),int(art.height*.95))
    left,top,right,bottom=box;h=max(1,bottom-top);cx=(left+right)/2
    # Keep the actual shoe ground line and allow room for the stance.
    ground=bottom-1;hip=(cx,top+.56*h);length=.235*h
    im=Image.new("RGB",art.size,"white");d=ImageDraw.Draw(im)
    width=max(3,round(h*.014));radius=max(3,round(h*.015))
    d.line((max(0,cx-h*.30),ground,min(art.width-1,cx+h*.30),ground),fill="#888888",width=max(1,width//4))
    for index,color in ((1,"#e34d28"),(0,"#1763ce")):
        offset,lift,toelift=PHASES[phase][index]
        hx=cx+h*offset;hy=ground-h*lift
        toe=(hx+.095*h,ground-h*toelift)
        ankle=(hx+.025*h,hy-.035*h)
        dx,dy=ankle[0]-hip[0],ankle[1]-hip[1]
        distance=max(.001,math.hypot(dx,dy));half=min(distance/2,length*.995)
        bend=math.sqrt(max(0,length*length-half*half))
        # A forward knee bend in this right-facing profile.
        knee=((hip[0]+ankle[0])/2+dy/distance*bend,(hip[1]+ankle[1])/2-dx/distance*bend)
        d.line([hip,knee,ankle],fill=color,width=width,joint="curve")
        d.line([(hx,hy),toe],fill=color,width=width*2)
        for x,y in (hip,knee,ankle):
            d.ellipse((x-radius,y-radius,x+radius,y+radius),fill=color,outline="white",width=max(1,width//5))
    out=BytesIO();im.save(out,format="PNG")
    return out.getvalue()

def correction_graph(ref, guide, view, seed):
    # Image 1 is the existing arm/body pose; image 2 is geometry only.
    prompt=("EDIT ONLY THE LEGS AND SHOES below the hips in image 1. Keep the existing head, torso, "
            "shoulders, arms and hands, camera and character appearance unchanged. Image 2 is a precise "
            "lower-body pose diagram: blue is the near leg, orange is the far leg; gray is the ground. "
            "Match the hip, knee, ankle, heel and toe positions in image 2. In stance a heel or toe contacts "
            "the ground; the swinging foot must be visibly off the floor. Bend the ankle and knee, roll "
            "from heel to toe, and swing the legs apart instead of sliding flat feet. Preserve shoe design "
            "and leg length. Do not draw the diagram, lines, colors, circles or ground line in the result. "
            "Both feet must be distinguishable. ")
    from comfy_workflow import WALK_PRESETS
    graph=comfy_client.build_workflow(ref,view,custom=prompt+WALK_PRESETS[view][1],seed=seed)
    graph["13"]={"class_type":"LoadImage","inputs":{"image":guide}}
    for node in ("7","8"):
        graph[node]["inputs"]["image2"]=["13",0]
    return graph

class WalkCycles(CharacterViews):
    def fix_footwork(self, parent):
        with self.lock:
            record=self.get(parent)
            if not all(v["state"]=="ready" for v in record["views"]):
                raise ValueError("Complete the walk first")
            # Snapshot frames and retain the previous cycle, even if corrected frames are regenerated.
            sources=[self.file(parent,v["view"]+".png").read_bytes() for v in record["views"]]
            digest=hashlib.sha256(("footwork-v1:"+parent).encode())
            for data in sources:digest.update(hashlib.sha256(data).digest())
            key=digest.hexdigest()
            folder=self._folder(key)
            if not (folder/"views.json").exists():
                folder.mkdir(exist_ok=True)
                self._write(folder/"reference.png",self.file(parent,"reference.png").read_bytes())
                for v,data in zip(record["views"],sources):
                    self._write(folder/("source-"+v["view"]+".png"),data)
                self._save(key,{"id":key,"name":(record["name"]+" · footwork")[:100],"created":time.time(),
                    "footwork_parent":parent,"views":[{"view":k,"label":v[0],"state":"waiting"} for k,v in self.presets.items()]})
            self._schedule(key)
            return self.get(key)

    def _submit_waiting(self,key,record,waiting):
        if not record.get("footwork_parent"):
            return super()._submit_waiting(key,record,waiting)
        folder=self._folder(key)
        # Guides use the same base side view for a consistent ground line.
        base=(folder/"reference.png").read_bytes()
        for row in waiting:
            view=row["view"]
            try:
                data=(folder/("source-"+view+".png")).read_bytes()
                reference=comfy_client.upload_image(data)
                # Normalize the guide canvas to the input frame size if Comfy returned a different resolution.
                guide=leg_guide(base,list(self.presets).index(view))
                with Image.open(BytesIO(data)) as frame,Image.open(BytesIO(guide)) as image:
                    if image.size!=frame.size:
                        out=BytesIO();image.resize(frame.size,Image.Resampling.LANCZOS).save(out,format="PNG");guide=out.getvalue()
                guide_ref=comfy_client.upload_image(guide)
                graph=correction_graph(reference,guide_ref,view,int(key[:15],16)+row.get("attempt",0))
                job=comfy_client.queue(graph)["prompt_id"]
                self._change(key,view,state="queued",prompt_id=job,submitted=time.time())
            except Exception:
                self._change(key,view,state="error",error="Footwork correction failed to queue. Retry.")
