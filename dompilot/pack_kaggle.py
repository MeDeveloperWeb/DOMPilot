r"""
Stage code + data for Kaggle.

    .venv\Scripts\python dompilot\pack_kaggle.py

Makes:
    kaggle/dataset/...         -> upload:  kaggle datasets version -p kaggle/dataset -m "notes" -r tar
    kaggle/kernel/*.ipynb      -> run:     kaggle kernels push -p kaggle/kernel
    dist/dompilot-kaggle.zip   -> same data as a zip, for uploading by hand on the website
"""

import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ["dompilot/model.py", "dompilot/train.py", "data/train.jsonl", "data/val.jsonl"]
NOTEBOOK = "notebooks/train_kaggle.ipynb"


def main() -> None:
    missing = [f for f in FILES + [NOTEBOOK] if not (ROOT / f).exists()]
    if missing:
        raise SystemExit(f"missing: {missing}  (run: python dompilot/data_prep.py --all)")

    for f in FILES:                                         # dataset folder for the API
        dest = ROOT / "kaggle" / "dataset" / f
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, dest)
        print(f"  staged {f}  ({(ROOT / f).stat().st_size / 1e6:.1f} MB)")
    shutil.copy2(ROOT / NOTEBOOK, ROOT / "kaggle" / "kernel" / Path(NOTEBOOK).name)
    print(f"  staged {NOTEBOOK}")

    out = ROOT / "dist" / "dompilot-kaggle.zip"             # zip for manual upload
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in FILES:
            z.write(ROOT / f, f)
    print(f"saved {out}  ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
