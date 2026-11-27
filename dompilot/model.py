"""
DOMPilot model (Phase 3): pretrained encoder + 3 small heads.  HANDOFF §6.2.

For one step we have an instruction q and N element lines e_0..e_N-1.
Each pair "[CLS] q [SEP] e_i [SEP]" goes through the encoder.

    element head:  pair vector -> 1 score per element   -> softmax over elements -> target
    op head:       target pair, average of the element's tokens -> CLICK/TYPE/SELECT
    value head:    target pair, each instruction token -> "span starts here" / "span ends here"

Training uses the GOLD target for the op and value heads (teacher forcing);
prediction uses the model's own chosen target.
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
from transformers import AutoModelForSequenceClassification, AutoTokenizer

DEFAULT_ENCODER = "cross-encoder/ms-marco-MiniLM-L6-v2"   # 22M params, already scores (query, text) relevance
OPS = ["CLICK", "TYPE", "SELECT"]                          # what Mind2Web labels; SCROLL/DONE handled outside the model
MAX_LEN = 192                                              # tokens per (instruction, element) pair
MAX_SPAN = 24                                              # longest value the model may copy, in tokens
NEG = -1e4                                                 # "minus infinity" that is safe in fp16


class DOMPilot(nn.Module):
    def __init__(self, encoder_name: str = DEFAULT_ENCODER):
        super().__init__()
        self.encoder_name = encoder_name
        base = AutoModelForSequenceClassification.from_pretrained(encoder_name, num_labels=1)
        self.encoder = base.base_model                      # the transformer itself
        hidden = self.encoder.config.hidden_size
        self.dropout = nn.Dropout(0.1)

        # Element head: reuse the cross-encoder's trained relevance scorer if it has one.
        clf = getattr(base, "classifier", None)
        self.element_head = clf if isinstance(clf, nn.Linear) and clf.out_features == 1 else nn.Linear(hidden, 1)
        # Op head reads the AVERAGE of the element's own token vectors, not the pooled vector:
        # the cross-encoder's pooler is saturated (rows ~99% identical, tuned only for relevance),
        # and a probe on it could not learn ops. Element-token mean + LayerNorm learned them at once.
        self.op_head = nn.Sequential(nn.LayerNorm(hidden), nn.Linear(hidden, len(OPS)))
        self.value_head = nn.Linear(hidden, 2)               # [start score, end score] per token

    def encode(self, input_ids, attention_mask, token_type_ids=None):
        out = self.encoder(input_ids=input_ids, attention_mask=attention_mask, token_type_ids=token_type_ids)
        pooled = out.pooler_output if getattr(out, "pooler_output", None) is not None else out.last_hidden_state[:, 0]
        return self.dropout(pooled), out.last_hidden_state

    def forward(self, batch: dict, use_rows=None) -> dict:
        """
        batch: output of Collator (all pairs of all examples, flattened into rows).
        use_rows: which row's vector feeds the op/value heads, one per example.
                  Training: the gold target rows. Prediction: the argmax rows.
        """
        pooled, tokens = self.encode(batch["input_ids"], batch["attention_mask"], batch.get("token_type_ids"))

        # element scores, regrouped per example and padded with NEG
        scores = self.element_head(pooled).squeeze(-1)                     # (rows,)
        counts = batch["counts"]
        elem_logits = torch.full((len(counts), max(counts)), NEG, device=scores.device, dtype=scores.dtype)
        for i, chunk in enumerate(torch.split(scores, counts)):
            elem_logits[i, : len(chunk)] = chunk

        if use_rows is None:
            first = torch.tensor([0] + list(counts[:-1]), device=scores.device).cumsum(0)
            use_rows = first + elem_logits.argmax(-1)

        row_tokens = tokens[use_rows]                                      # (examples, len, hidden)
        q_mask = batch["question_mask"][use_rows]                          # instruction tokens
        e_mask = batch["attention_mask"][use_rows].bool() & ~q_mask        # element tokens (+ [SEP]s)
        e_mask[:, 0] = False                                               # not [CLS]
        e_mean = (row_tokens * e_mask[..., None]).sum(1) / e_mask.sum(1, keepdim=True).clamp(min=1)
        op_logits = self.op_head(self.dropout(e_mean))                     # (examples, 3)

        span = self.value_head(row_tokens)                                 # (examples, len, 2)
        start_logits = span[..., 0].masked_fill(~q_mask, NEG)
        end_logits = span[..., 1].masked_fill(~q_mask, NEG)

        return {"elem_logits": elem_logits, "op_logits": op_logits,
                "start_logits": start_logits, "end_logits": end_logits, "use_rows": use_rows}


def compute_loss(out: dict, batch: dict, lambda_op: float = 1.0, lambda_span: float = 1.0) -> dict:
    """L = L_elem + λ1·L_op + λ2·L_span  (span loss only where the value is in the goal)."""
    l_elem = F.cross_entropy(out["elem_logits"].float(), batch["target"])
    l_op = F.cross_entropy(out["op_logits"].float(), batch["op"])
    has = batch["has_span"]
    if has.any():
        l_span = (F.cross_entropy(out["start_logits"][has].float(), batch["start"][has])
                  + F.cross_entropy(out["end_logits"][has].float(), batch["end"][has])) / 2
    else:
        l_span = out["start_logits"].sum() * 0.0
    total = l_elem + lambda_op * l_op + lambda_span * l_span
    return {"loss": total, "elem": l_elem.item(), "op": l_op.item(), "span": l_span.item()}


class Collator:
    """List of examples (data_prep.py format) -> one batch of tensors."""

    def __init__(self, tokenizer, max_len: int = MAX_LEN):
        self.tok = tokenizer
        self.max_len = max_len

    def __call__(self, examples: list[dict]) -> dict:
        firsts, seconds, counts = [], [], []
        for ex in examples:
            n = len(ex["elements"])
            firsts += [ex["instruction"]] * n
            seconds += [line.split(" ", 1)[1] for line in ex["elements"]]   # drop "[i]": order is not a clue
            counts.append(n)

        enc = self.tok(firsts, seconds, padding=True, truncation="longest_first",
                       max_length=self.max_len, return_offsets_mapping=True, return_tensors="pt")
        offsets = enc.pop("offset_mapping")
        rows = len(firsts)
        question_mask = torch.zeros(enc["input_ids"].shape, dtype=torch.bool)
        for r in range(rows):
            for t, sid in enumerate(enc.sequence_ids(r)):
                if sid == 0:
                    question_mask[r, t] = True

        batch = dict(enc)
        batch["offsets"] = offsets
        batch["question_mask"] = question_mask
        batch["counts"] = counts

        # labels (only present in training/validation data)
        if "target" in examples[0]:
            first_row = [sum(counts[:i]) for i in range(len(counts))]
            gold_rows = [first_row[i] + ex["target"] for i, ex in enumerate(examples)]
            starts, ends, has = [], [], []
            for ex, r in zip(examples, gold_rows):
                s, e = char_span_to_tokens(ex.get("value_span"), offsets[r], question_mask[r])
                starts.append(s); ends.append(e); has.append(s >= 0)
            batch["gold_rows"] = torch.tensor(gold_rows)
            batch["target"] = torch.tensor([ex["target"] for ex in examples])
            batch["op"] = torch.tensor([OPS.index(ex["op"]) for ex in examples])
            batch["start"] = torch.tensor([max(s, 0) for s in starts])
            batch["end"] = torch.tensor([max(e, 0) for e in ends])
            batch["has_span"] = torch.tensor(has)
        return batch


def char_span_to_tokens(span, offsets, q_mask):
    """Character span in the instruction -> (start token, end token), or (-1, -1)."""
    if not span:
        return -1, -1
    c_start, c_end = span
    start = end = -1
    for t in range(len(offsets)):
        if not q_mask[t]:
            continue
        a, b = offsets[t].tolist()
        if start == -1 and a <= c_start < b:
            start = t
        if a < c_end <= b:
            end = t
    if start == -1 or end == -1 or end < start:
        return -1, -1                        # value cut off by truncation
    return start, end


def to_device(batch: dict, device) -> dict:
    return {k: (v.to(device) if torch.is_tensor(v) else v) for k, v in batch.items()}


@torch.no_grad()
def decode(out: dict, batch: dict, instructions: list[str]) -> list[dict]:
    """Model outputs -> typed actions: {op, target, value, confidence}."""
    elem_p = out["elem_logits"].float().softmax(-1)
    op_p = out["op_logits"].float().softmax(-1)
    results = []
    for i, instr in enumerate(instructions):
        t = int(elem_p[i].argmax())
        o = int(op_p[i].argmax())
        value = ""
        if OPS[o] in ("TYPE", "SELECT"):
            s_log, e_log = out["start_logits"][i].float(), out["end_logits"][i].float()
            # best (start, end) with start <= end < start + MAX_SPAN
            pair = s_log[:, None] + e_log[None, :]
            n = pair.shape[0]
            valid = torch.ones(n, n, dtype=torch.bool, device=pair.device).triu() & \
                ~torch.ones(n, n, dtype=torch.bool, device=pair.device).triu(MAX_SPAN)
            pair = pair.masked_fill(~valid, float("-inf"))
            s, e = divmod(int(pair.argmax()), n)
            offs = batch["offsets"][int(out["use_rows"][i])]
            value = instr[int(offs[s][0]): int(offs[e][1])]
        results.append({"op": OPS[o], "target": t, "value": value,
                        "confidence": round(float(elem_p[i, t] * op_p[i, o]), 4)})
    return results


def load_tokenizer(encoder_name: str = DEFAULT_ENCODER):
    return AutoTokenizer.from_pretrained(encoder_name)
