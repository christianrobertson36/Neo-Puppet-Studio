"""Build a ComfyUI API prompt for a single reference image."""
import secrets

PRESETS = {
    "neutral": "Stand upright facing forward, arms slightly away from body.",
    "singing": "Stand singing into a handheld microphone.",
    "guitar": "Stand holding an acoustic guitar naturally.",
    "sitting": "Sit naturally, full body visible.",
    "pointing": "Stand pointing to the side with one arm.",
    "waving": "Stand waving with one raised hand.",
}

# Each view is generated as a separate image from the same original
# reference, rather than chaining edits and accumulating identity drift.
VIEW_PRESETS = {
    "view-front": ("Front · 0°", "Full-body orthographic front view, directly facing the camera."),
    "view-three-quarter": ("Front ¾ · 45°", "Full-body orthographic three-quarter front view, turned 45 degrees toward the viewer's right. Show the front and one side."),
    "view-side": ("Side · 90°", "Full-body orthographic side profile, turned 90 degrees toward the viewer's right. Show the character's side, not a three-quarter view."),
    "view-rear-quarter": ("Rear ¾ · 135°", "Full-body orthographic rear three-quarter view, turned 135 degrees toward the viewer's right. Show the back and one side; the face mostly away."),
    "view-back": ("Back · 180°", "Full-body orthographic back view, directly facing away from the camera. Show the back of the head and clothing, no frontal facial features."),
}
PRESETS.update({key: instruction + " Keep a neutral standing A-pose, arms slightly away from body, feet planted, same camera height, scale and framing. Rotate the whole character, not just the head. Do not add accessories."
                for key, (_, instruction) in VIEW_PRESETS.items()})


# Eight evenly spaced gait samples, all generated from the same side reference.
# Near/far are relative to the camera; the character faces screen right.
_WALK_PHASES = [
    ("Contact A", "near leg forward with heel touching the ground, far leg behind with toe touching, near arm swung back and far arm forward"),
    ("Down A", "near leg bearing weight with knee slightly bent and foot flat, far foot lifting behind, torso slightly lowered, arms approaching neutral"),
    ("Passing A", "near leg straight supporting the body, far knee bent swinging past it, feet clearly distinguishable, arms near neutral"),
    ("Up A", "near heel raised with toe still planted, far knee forward with foot just above ground, far arm back and near arm forward"),
    ("Contact B", "far leg forward with heel touching ground, near leg behind with toe touching, far arm swung back and near arm forward"),
    ("Down B", "far leg bearing weight with knee slightly bent and foot flat, near foot lifting behind, torso slightly lowered, arms approaching neutral"),
    ("Passing B", "far leg straight supporting the body, near knee bent swinging past it, feet clearly distinguishable, arms near neutral"),
    ("Up B", "far heel raised with toe still planted, near knee forward with foot just above ground, near arm back and far arm forward"),
]
WALK_PRESETS = {
    f"walk-{i+1:02d}": (label, "One exact frame of a natural relaxed side-profile walk cycle, facing screen right: " + phase +
        ". Keep the same head orientation and expression, camera, body scale and ground line as the reference. "
        "Keep the character centered, no scene or motion blur. Show both legs and both arms where anatomically visible, with correct overlap. "
        "Keep limbs their original length, do not add or remove limbs. Make the heel strike, toe push-off and airborne swing foot unmistakable. Rotate the shoes at the ankles; do not leave both feet flat or slide them along the floor.")
    for i,(label,phase) in enumerate(_WALK_PHASES)
}
PRESETS.update({key:instruction for key,(_,instruction) in WALK_PRESETS.items()})


def build_workflow(image, pose="neutral", custom="", seed=None):
    instruction = custom.strip() or PRESETS[pose]
    prompt = ("Preserve the exact character identity, face, clothing, proportions, "
              "colors and illustration style of the reference. " + instruction +
              " Show one complete character, centered, on a plain white background. "
              "No text, no additional characters, no cropped limbs.")
    graph = {}
    def node(i, kind, **inputs):
        graph[str(i)] = {"class_type": kind, "inputs": inputs}
        return [str(i), 0]
    model = node(1, "UNETLoader", unet_name="qwen_image_edit_2511_fp8mixed.safetensors", weight_dtype="default")
    clip = node(2, "CLIPLoader", clip_name="qwen_2.5_vl_7b_fp8_scaled.safetensors", type="qwen_image", device="default")
    vae = node(3, "VAELoader", vae_name="qwen_image_vae.safetensors")
    model = node(4, "LoraLoaderModelOnly", model=model, lora_name="Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors", strength_model=1.0)
    ref = node(5, "LoadImage", image=image)
    ref = node(6, "FluxKontextImageScale", image=ref)
    pos = node(7, "TextEncodeQwenImageEditPlus", clip=clip, vae=vae, image1=ref, prompt=prompt)
    neg = node(8, "TextEncodeQwenImageEditPlus", clip=clip, vae=vae, image1=ref, prompt="")
    latent = node(9, "VAEEncode", pixels=ref, vae=vae)
    sample = node(10, "KSampler", model=model, positive=pos, negative=neg, latent_image=latent, seed=secrets.randbits(63) if seed is None else seed, steps=4, cfg=1.0, sampler_name="euler", scheduler="simple", denoise=1.0)
    decoded = node(11, "VAEDecode", samples=sample, vae=vae)
    node(12, "SaveImage", images=decoded, filename_prefix="NeoPuppet/pose")
    return graph

