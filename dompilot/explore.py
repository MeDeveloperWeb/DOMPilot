r"""
Phase 2 warm-up: look inside one Mind2Web file.

Run:
    .venv\Scripts\python dompilot\explore.py
"""

import json
from huggingface_hub import hf_hub_download

# download (cached after first time) the smallest train file
path = hf_hub_download("osunlp/Mind2Web", "data/train/train_10.json", repo_type="dataset")

with open(path, encoding="utf-8") as f:
    tasks = json.load(f)          # list of dicts

print("tasks in file:", len(tasks))

task = tasks[3]                   # try other numbers: 0 .. len(tasks)-1
print("goal:", task["confirmed_task"])
print("steps:", len(task["actions"]))

for step in task["actions"]:
    op = step["operation"]
    print(op["op"], repr(op["value"]),
          "| correct:", len(step["pos_candidates"]),
          "| wrong:", len(step["neg_candidates"]))
