"""Test helpers for RESEARCH E36 (not collected by pytest).

make_tiny_laya(folder): a laya-browser folder with the real file layout (config.json, fp16 model.safetensors,
tokenizer/) but a tiny random model and a character-level tokenizer, so loader / cache / runtime tests run in
seconds without the 644 MB checkpoint.
old_load_laya(folder): laya_model.load_laya as it was before E36 (random init of every weight, the whole fp16 file
converted to a second fp32 copy, then copied in) - the reference the new loader must match bit for bit.
"""
import json
import string
import sys
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
from laya_model import LayaBrowserConfig, LayaBrowserModel  # noqa: E402

TINY_ENCODER = {
    "architectures": ["ModernBertForMaskedLM"], "model_type": "modernbert",
    "hidden_size": 64, "intermediate_size": 96, "num_hidden_layers": 4, "num_attention_heads": 2,
    "layer_types": ["full_attention", "sliding_attention", "sliding_attention", "full_attention"],
    "global_attn_every_n_layers": 3, "local_attention": 128, "max_position_embeddings": 8192,
    "pad_token_id": 0, "cls_token_id": 1, "sep_token_id": 2, "bos_token_id": 1, "eos_token_id": 2, "mask_token_id": 4,
    "norm_bias": False, "mlp_bias": False, "attention_bias": False, "hidden_activation": "gelu",
    "embedding_dropout": 0.0, "mlp_dropout": 0.0, "attention_dropout": 0.0, "norm_eps": 1e-5,
    "rope_parameters": {"full_attention": {"rope_theta": 160000, "rope_type": "default"},
                        "sliding_attention": {"rope_theta": 10000, "rope_type": "default"}},
    "reference_compile": False,
}
# the keys load_laya drops are kept, as in the real config.json
TINY_CONFIG = {"architectures": ["LayaBrowserModel"], "model_type": "laya_browser", "auto_map": {}, "torch_dtype": "float16",
               "laya_fmt": "v5", "head_layers": 2, "n_act": 2, "max_len": 1024, "head_max_len": 768,
               "temperature": [4.5, 1.0, 1.0], "amp_dtype": "bf16", "max_options": 60,
               "page_text_chars": 100}          # one token per character: keeps sequences under max_len


def _tokenizer(folder: Path):
    from tokenizers import Regex, Tokenizer, models, pre_tokenizers
    from transformers import PreTrainedTokenizerFast
    special = ["[PAD]", "[CLS]", "[SEP]", "[UNK]", "[MASK]"]
    vocab = {t: i for i, t in enumerate(special + sorted(set(string.printable) - set("\x0b\x0c")))}
    tk = Tokenizer(models.WordLevel(vocab, unk_token="[UNK]"))
    tk.pre_tokenizer = pre_tokenizers.Split(Regex("."), behavior="isolated")     # one token per character
    PreTrainedTokenizerFast(tokenizer_object=tk, pad_token="[PAD]", cls_token="[CLS]", sep_token="[SEP]",
                            unk_token="[UNK]", mask_token="[MASK]").save_pretrained(str(folder / "tokenizer"))
    return len(vocab)


def make_tiny_laya(folder, seed: int = 0) -> Path:
    from safetensors.torch import save_file
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    vocab = _tokenizer(folder)
    cfg = {**TINY_CONFIG, "encoder_config": {**TINY_ENCODER, "vocab_size": vocab}}
    (folder / "config.json").write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    raw = {k: v for k, v in cfg.items() if k not in ("architectures", "auto_map", "model_type", "torch_dtype", "laya_fmt")}
    model = LayaBrowserModel(LayaBrowserConfig(**raw))
    g = torch.Generator().manual_seed(seed)
    with torch.no_grad():
        for name, p in model.named_parameters():
            noise = torch.randn(p.shape, generator=g) * 0.1
            p.copy_(1.0 + noise if "norm" in name and name.endswith("weight") else noise)
        model.temperature.copy_(torch.tensor(cfg["temperature"]))      # the real checkpoint stores it too
    save_file({k: v.detach().half().contiguous() for k, v in model.state_dict().items()}, str(folder / "model.safetensors"))
    return folder


def old_load_laya(folder, threads: int = 0):
    """laya_model.load_laya before RESEARCH E36, verbatim."""
    from safetensors.torch import load_file
    from transformers import AutoTokenizer
    folder = Path(folder)
    raw = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    for k in ("architectures", "auto_map", "model_type", "torch_dtype", "laya_fmt"):
        raw.pop(k, None)
    model = LayaBrowserModel(LayaBrowserConfig(**raw))
    state = load_file(str(folder / "model.safetensors"))
    missing, unexpected = model.load_state_dict({k: v.float() for k, v in state.items()}, strict=False)
    if [m for m in missing if m != "temperature"] or unexpected:
        raise RuntimeError(f"laya checkpoint mismatch: missing {missing[:5]} unexpected {unexpected[:5]}")
    model._tok = AutoTokenizer.from_pretrained(str(folder / "tokenizer"))
    if threads:
        torch.set_num_threads(threads)
    return model.float().eval()


# three fixed requests (DOMPilot item lists -> laya_adapter.make_page), used by the loader checks
REQUESTS = [
    {"items": [("link", "Travel"), ("link", "Poetry"), ("input", "Search"), ("button", "Add to basket")],
     "goal": "open Travel", "history": [], "url": "https://books.toscrape.com/", "title": "All products",
     "text": "Books to Scrape We love being scraped! Home All products Travel Mystery Historical Fiction Poetry"},
    {"items": [("input", "Username"), ("input", "Password"), ("button", "Login"), ("link", "Forgot password?")],
     "goal": "type secret_sauce into Password", "history": ["[textbox] Username -> TYPE: standard_user"],
     "url": "https://www.saucedemo.com/", "title": "Swag Labs", "text": "Swag Labs Accepted usernames are: standard_user"},
    {"items": [("select", "Sort by"), ("button", "Add to cart"), ("button", "Add to cart"), ("link", "Sauce Labs Backpack"),
               ("checkbox", "Remember me"), ("link", "Cart")] + [("link", f"Item number {i}") for i in range(30)],
     "goal": "click Cart", "history": ["[link] Sauce Labs Backpack -> CLICK"], "url": "https://www.saucedemo.com/inventory",
     "title": "Products", "text": "Products Sauce Labs Backpack $29.99 Add to cart " * 5},
]
