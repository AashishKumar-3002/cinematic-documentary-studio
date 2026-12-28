"""Optional FP8-on-disk T5 for the studio LTX route. No network calls."""
import gc


def blockers(device, available, disk=None, gpu=None):
    # Conservative admission policy for the 320x192, 9-frame smoke test only.
    issues = []
    minimum = {"cpu": 11500, "mps": 8200, "cuda": 6600}[device]
    if available < minimum:
        issues.append(f"Need {minimum} MiB available host memory ({minimum - available} MiB more)")
    if gpu is not None and gpu < 2400:
        issues.append("Free at least 2400 MiB of CUDA memory")
    if disk is not None and disk < 18000:
        issues.append("Reserve 18000 MiB for compact installation and staging")
    return issues


def require_memory(device):
    import psutil
    import torch

    gpu = torch.cuda.mem_get_info()[0] >> 20 if device == "cuda" else None
    errors = blockers(device, psutil.virtual_memory().available >> 20, gpu=gpu)
    if errors:
        raise ValueError(", ".join(errors))


def streamed_forward(model, weights, ids, mask):
    """Materialize only one T5 block at a time. Never cast the entire file."""
    import torch
    from safetensors import safe_open

    with safe_open(str(weights), framework="pt", device="cpu") as file:
        keys = set(file.keys())
        if any("scale" in k for k in keys):
            raise ValueError("Scaled FP8 checkpoints are unsupported")

        def load(module, prefix):
            state = {}
            for key, param in module.named_parameters():
                tensor = file.get_tensor(prefix + key)
                if tensor.shape != param.shape:
                    raise ValueError(f"Wrong T5 geometry for {prefix}{key}")
                state[key] = tensor.float()
            module.load_state_dict(state, strict=True, assign=True)

        def attach(module, prefix):
            module.register_forward_pre_hook(lambda m, args: load(m, prefix))
            def release(m, args, result):
                m.to_empty(device="meta")
            module.register_forward_hook(release)

        attach(model.shared, "shared." if "shared.weight" in keys else "encoder.embed_tokens.")
        for i, block in enumerate(model.encoder.block):
            attach(block, f"encoder.block.{i}.")
        attach(model.encoder.final_layer_norm, "encoder.final_layer_norm.")
        with torch.no_grad():
            hidden = model(input_ids=ids, attention_mask=mask).last_hidden_state
        if not torch.isfinite(hidden).all():
            raise ValueError("Non-finite T5 output")
        return hidden


def encode(directory, take, dtype):
    import torch
    from transformers import T5Config, T5EncoderModel, T5Tokenizer

    folder = directory / "text_encoder"
    tokenizer = T5Tokenizer.from_pretrained(str(directory / "tokenizer"), local_files_only=True)
    batch = tokenizer([take["prompt"].strip(), take.get("negative", "").strip()],
                      return_tensors="pt", padding="max_length", truncation=True, max_length=128)
    config = T5Config.from_pretrained(str(folder), local_files_only=True)
    with torch.device("meta"):
        model = T5EncoderModel(config).eval()
    hidden = streamed_forward(model, folder / "compact.safetensors",
                              batch.input_ids, batch.attention_mask)
    del model, tokenizer
    gc.collect()
    return dict(prompt_embeds=hidden[:1].to(dtype), negative_prompt_embeds=hidden[1:].to(dtype),
                prompt_attention_mask=batch.attention_mask[:1].bool(),
                negative_prompt_attention_mask=batch.attention_mask[1:].bool())
