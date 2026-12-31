"""Offline integration test with tiny random weights, no creative quality claim."""
import json
import tempfile
from pathlib import Path

def run(root):
    import torch
    from transformers import T5Config, T5EncoderModel, T5Tokenizer
    from diffusers import (AutoencoderKLLTXVideo, LTXVideoTransformer3DModel,
                           LTXConditionPipeline, FlowMatchEulerDiscreteScheduler)
    from safetensors.torch import save_file
    import sentencepiece as sp
    from tools.ltx_compact import encode, streamed_forward

    torch.manual_seed(12)
    torch.set_num_threads(2)
    sp.SentencePieceTrainer.train(sentence_iterator=iter(["a lantern rises over the hills"]*12),
        model_prefix=str(root/"test"), vocab_size=24, hard_vocab_limit=False,
        pad_id=0, unk_id=2, bos_id=-1, eos_id=1, minloglevel=2)
    tok = T5Tokenizer(str(root/"test.model"), extra_ids=0)
    cfg = T5Config(vocab_size=32, d_model=32, d_ff=64, d_kv=8, num_heads=4, num_layers=2)
    model = T5EncoderModel(cfg).eval()
    vae = AutoencoderKLLTXVideo(latent_channels=8, block_out_channels=(8,16,16,16),
        decoder_block_out_channels=(8,16,16,16), layers_per_block=(1,)*5,
        decoder_layers_per_block=(1,)*5)
    tr = LTXVideoTransformer3DModel(in_channels=8, out_channels=8, num_attention_heads=2,
        attention_head_dim=32, cross_attention_dim=64, num_layers=1, caption_channels=32)
    pipe = LTXConditionPipeline(tokenizer=tok, text_encoder=model, vae=vae, transformer=tr,
                                scheduler=FlowMatchEulerDiscreteScheduler())
    pipe.save_pretrained(root)
    folder = root/"text_encoder"
    (folder/"model.safetensors").unlink()
    weights = folder/"compact.safetensors"
    tensors = {k: v.to(torch.float8_e4m3fn) for k,v in model.named_parameters()}
    save_file(tensors, str(weights))
    model.load_state_dict({k:v.float() for k,v in tensors.items()},strict=False)
    ids = torch.tensor([[3,4,5]])
    mask = torch.ones_like(ids)
    with torch.device("meta"):
        empty = T5EncoderModel(cfg).eval()
    torch.testing.assert_close(streamed_forward(empty,weights,ids,mask),
                               model(ids,attention_mask=mask).last_hidden_state)
    assert all(p.is_meta for p in empty.parameters())
    args = encode(root, {"prompt":"a lantern rises"}, torch.float32)
    pipe = LTXConditionPipeline.from_pretrained(str(root), tokenizer=None, text_encoder=None,
        local_files_only=True, use_safetensors=True, torch_dtype=torch.float32)
    pipe.vae.enable_tiling()
    clip = pipe(**args, width=96,height=64,num_frames=9,num_inference_steps=2).frames[0]
    assert len(clip)==9 and clip[0].size==(96,64)
    print("Streaming equivalence, release and 9-frame inference passed")

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
