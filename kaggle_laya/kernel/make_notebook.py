"""Writes train_laya_kaggle.ipynb (run once locally: .venv\\Scripts\\python kaggle_laya\\kernel\\make_notebook.py)."""
import json
from pathlib import Path

cells = [
    ("markdown", """# DOMPilot — fine-tune Laya on Kaggle GPU (RESEARCH H28; v5 = E51: continue from v4 on every step in all 3 forms)
Laya replaces MiniLM as DOMPilot's decision model (Prakash, 2026-11-26). Start: `cklxx/laya-browser` v19s
(revision 645cf366, Apache-2.0). Data: DOMPilot's run-6 set (goal / step command / paraphrase) + page text.
Needs **GPU** and **Internet on** (pip + HuggingFace download)."""),
    ("code", """!pip install -q "transformers==5.22.2" "safetensors>=0.4" "huggingface_hub>=0.30"
import torch, transformers
print('torch', torch.__version__, '| transformers', transformers.__version__)
assert torch.cuda.is_available(), 'NO GPU'
print('GPU:', torch.cuda.get_device_name(0))"""),
    ("code", """import glob, os, hashlib
find = lambda n: sorted(glob.glob(f'/kaggle/input/**/{n}', recursive=True))
DATA = os.path.dirname(find('data_v5/laya_train.jsonl')[0])      # E51: every train step as goal + step + para
CODE = os.path.dirname(find('train_laya.py')[0])
LAYA = os.path.dirname([p for p in find('model.safetensors') if 'laya-v4' in p or 'dompilot-laya-v4' in p][0])
h = hashlib.sha256(open(f'{LAYA}/model.safetensors', 'rb').read()).hexdigest()
assert h == '6fdb5de5d67c3f8744b1fee64f4aa25e148b991183e29e2f398a21fa5f624254', h   # v4 (E50)
print(DATA, CODE, LAYA)
!wc -l {DATA}/laya_train.jsonl {DATA}/laya_val.jsonl"""),
    ("markdown", "## 1. Sanity check: memorise 16 examples (loss should fall, train-set accuracy rise)"),
    ("code", """!cd {CODE} && python train_laya.py --laya {LAYA} --data {DATA} --out /kaggle/working/sanity --format full --limit 16 --epochs 4 --lr 1e-4"""),
    ("markdown", "## 2. Full fine-tune (E51: from v4, all 3 forms per step, full format, 1 epoch, lr 1e-5)"),
    ("code", """!cd {CODE} && python train_laya.py --laya {LAYA} --data {DATA} --out /kaggle/working/laya-dompilot --format full --epochs 1 --lr 1e-5 --batch 4 --accum 4"""),
    ("code", """!rm -rf /kaggle/working/sanity
!ls -la /kaggle/working/laya-dompilot && cat /kaggle/working/laya-dompilot/train_log.json"""),
]
nb = {"cells": [{"cell_type": t, "metadata": {}, "source": s.splitlines(keepends=True),
                 **({"outputs": [], "execution_count": None} if t == "code" else {})} for t, s in cells],
      "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                   "language_info": {"name": "python"}},
      "nbformat": 4, "nbformat_minor": 5}
Path(__file__).with_name("train_laya_kaggle.ipynb").write_text(json.dumps(nb, indent=1), encoding="utf-8")
print("written")
