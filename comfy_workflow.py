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
