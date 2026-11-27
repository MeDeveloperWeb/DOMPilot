# research_cpu_speed

I measured the machine and the model's real input shapes, never loading the Laya checkpoint. I did not change any project files; everything I wrote is in C:\Users\Acer\AppData\Local\Temp\laya_bench\ (tokens.py, bench.py, ab.py, ort_bench.py, ort_prof.py, torch_prof.py, onednn.py, blas.py). The `onnx` package went into a temp pylib folder there, not the project venv.

CPU: AMD Ryzen 7 5700U (Zen 2), 8 cores / 16 threads, 4 MB L2, 8 MB L3, 15 W laptop chip. torch reports AVX2 as the best instruction set: no AVX-512, no VNNI, no hardware bf16. PyTorch 2.15 uses MKL for matrix maths.

What Laya computes: 196.6M of its 322M parameters are the 256k-token embedding table. That table is only looked up, never multiplied, so per decision Laya computes like a ~125M model (22 encoder layers + 2 head layers).

Real input lengths (Laya's tokenizer only, live pages):
- 30-option CLICK: 721-832 tokens. 318 of those are the fixed rules text.
- TYPE on a login form: 447 tokens, of which 322 are rules.
- A CLICK whose words match nothing on Hacker News (169 elements): 6 chunks of ~860 tokens, 5,170 in total. This is the 8-11 s case seen in laya_gates.jsonl.
- Without the rules text, the same lines are 419-530 tokens (CLICK) and 145 (TYPE).

Synthetic benchmark: same model code, random weights, small vocab, 6 threads. It reproduces the live timings: 145 tokens 0.36 s, 450 tokens 1.0-1.2 s, 720 tokens 1.8-2.0 s, 860 tokens 2.0 s. On the PyTorch path, matrix multiplies take ~68% of the time, attention ~15%, and smaller ops the rest.

What I measured. Ratios are speedups over today's fp32; above 1 is faster.
- int8 (dynamic quantization of the encoder): 1.29-1.38x in an interleaved A/B, about 1.1-1.4x over all runs. E29 got 1.17x with the same picks on 5 of 5 commands.
- bf16: 7.7-9x slower. Ruled out.
- Batching: no gain. 6 sequences cost 6.1x one, 3 cost 3.0x.
- Threads: 6 threads ran ~1.6x faster than 4 (not interleaved). I did not try 8 because of the laptop shutdown risk.
- oneDNN in place of MKL: 1.2-1.57x on single matrix multiplies, but no gain on the whole model (0.91-1.03x interleaved).
- ONNX Runtime: its fp32 matrix multiply is 1.26x faster than PyTorch's, yet the whole exported model was 0.98x (int8 0.94-0.97x). Profiling showed 31% of its time spent in two ops (`Where`, `IsNaN`) that the exporter adds around attention.
- A hand-written sliding-window attention: exact, but no gain. PyTorch's own attention kernel already handles that mask at almost no extra cost.
- Model construction: 11.1 s spent filling the 127M non-embedding weights with random values before the checkpoint overwrites them, versus 0.07 s when built empty first.

The team already added the exact-label fast path (E34: 32 of 56 actions skip Laya) and the site memory (E33). The Laya calls left are paraphrased or guessed labels, `next`/`near` on duplicate labels, SELECT, and `if found`.

Conclusion: faster kernels give only ~1.3-1.4x on this CPU (int8). The big wins are fewer tokens per call (no rules text: 1.7-2.8x) and skipping calls whose result is already known (0 ms). Expected per decision with int8 plus no rules text: CLICK about 1.9-2.3 s → 0.7-0.9 s, TYPE about 1.1 s → 0.3 s, and a CLICK whose words match nothing on the page 4-11 s → 0 s.

## Techniques

### Skip CLICK calls that are certain to be refused (no word shared with any candidate) (small)
- idea: If the command is a CLICK and no candidate label shares a word with it, the existing word guard (E28) will refuse whatever Laya picks. So the outcome is always defer. Today that certain defer costs 4-11 s, because with no word overlap the shortlist is skipped and every element is scored in chunks of 30 plus a final round. Return the defer straight away, with no model call.
- fit: runtime.Runtime._decide_laya, before laya_decide. Compute asked = words(command without its verb). If op_of(command)=='CLICK' and asked and at least one non-select element is in sub, and no element in sub has asked & words(e.label), return status 'defer' with mismatch True, element sub[0], ranking [(e, 0.0) for e in sub], top_logit -inf and model_ms 0. That way plan_lang._found returns False, and _next/_near/_act raise StepFailed exactly as they do now.
- gain: A failed CLICK guess on a big page goes from 4-11 s to about 0 s. This is the patch path the E30 'optimistic program' contract depends on. Same decision, so no accuracy change.
- risks: Two different stop-word lists are used (shortlist.STOP and runtime.STOP_WORDS); checking the guard directly over sub avoids that. Pages that only have <select> elements must keep the model, because Laya then picks the operation itself. Needs unit tests for _found, _next and _near on the new result shape.
- sources: D:\re-light\minor-project\dompilot\runtime.py (_decide_laya mismatch guard), D:\re-light\minor-project\checkpoints\laya-browser\laya_gates.jsonl (13/46 absent probes took >4 s, up to 10.9 s), tokens.py measurement: no-overlap Hacker News CLICK = 6 chunks, 5,170 tokens

### Exact-label groups for next/near, and SELECT by exact option (small)
- idea: exact_match gives up when several copies of a label lead to different places, such as 6 x 'Add to cart'. But `click next` and `near` only need the label group from Laya; they choose the copy from page structure. When every exact-label copy has the same role, return the group without calling the model. Likewise, `select "V" from ...` can act directly when exactly one <select> has an option exactly equal to V.
- fit: Add Runtime.exact_group(command, elements) returning (op, [copies]), or a flag on exact_match. In plan_lang._next and _near, use the group as the ranking with mass 1.0 when it hits. _near costs 2 decides today (what + anchor), and the anchor is often exact too. The SELECT check goes in exact_match for verb 'select', using the option texts the collector already gathers.
- gain: Takes about 7 of the ~24 remaining model decisions in the 16 tasks to 0 ms (~1.5-2 s each). On Prakash's own app tests, where list buttons repeat, the share is larger.
- risks: Must require one role, so a link and a button with the same label are not merged. Copies of the same label in a hidden menu could be counted; this already applies to _next.
- sources: D:\re-light\minor-project\dompilot\runtime.py (exact_match, E34), D:\re-light\minor-project\checkpoints\run4\compare_modes_e34_exact_memory.json (remaining model decisions: next x3, near x4, select 0.97), D:\re-light\minor-project\dompilot\plan_lang.py (_next, _near)

### Cache decisions for identical inputs (small)
- idea: Laya gives the same output for the same token sequence, so cache the logits. When a non-exact label is used in `if found "X":` followed by `click "X"` on an unchanged page, the second call is a free cache hit. Retries after the stuck guard on an unchanged page hit the cache too.
- fit: In LayaBrowserModel.predict: key = (tuple(ids), tuple(markers), qtype) per sequence, a small OrderedDict LRU of about 128 entries, and a hit counter added to plan_lang stats (e.g. stats['laya_cache_hits']).
- gain: 0-20% of the remaining Laya calls, depending on how plans are written. Each hit saves 1-2 s. No accuracy change.
- risks: Page text that changes between reads (timers, video time) causes misses, which only costs speed. Memory use is negligible.
- sources: D:\re-light\minor-project\dompilot\laya_model.py (predict), D:\re-light\minor-project\dompilot\plan_lang.py (_found then click on the same page; _near's 2 decides)

### int8 dynamic quantization of the encoder (small)
- idea: Store the encoder's weights as 8-bit integers. PyTorch's int8 matrix multiply ran 1.62x faster than fp32 on this CPU's AVX2. The 2-layer head stays fp32 so its fast path keeps working. Weight memory for the encoder drops from 440 MB to 110 MB.
- fit: In laya_model.load_laya(folder, threads, int8=False), apply torch.ao.quantization.quantize_dynamic(model.encoder, {nn.Linear}, dtype=torch.qint8, inplace=True), behind env DOMPILOT_INT8=1 in Runtime.__init__. Keep fp32 as the default until the accuracy checks pass.
- gain: 1.3-1.4x per decision, e.g. ~2.0 s -> ~1.5 s at 720 tokens, plus about 330 MB less RAM.
- risks: ModernBERT has activation outliers, and plain dynamic quantization uses one scale per tensor. Picks near a tie can flip (E29 only tested 5 commands). PyTorch's built-in quantize_dynamic is deprecated (already noted in E20), so pin torch or move to torchao later. Quantizing the head as well needs its fast path turned off and gains only about 2%.
- sources: bench.py / ab.py on this CPU: interleaved 1.38x at 450 tokens, 1.29x at 720 (range 1.1-1.4x over all runs), D:\re-light\minor-project\RESEARCH.md E29 (2.7 -> 2.3 s, same picks 5/5), https://huggingface.co/stellars/mmBERT-base-openvino-int8 (ModernBERT activation outliers; SmoothQuant used), https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html (AVX2 without VNNI: saturation, reduce_range / U8U8)

### Drop the fixed rules text from Laya's input (short format) on the current checkpoint (small)
- idea: Every question carries the same ~300-token rules text. Text that never changes cannot help Laya tell options apart. Removing it shortens sequences by 40% (30-option CLICK) to 67% (TYPE), and time is roughly proportional to length on this CPU. The planned fine-tune (H28) already trains without it; this tests the downloaded checkpoint without it now.
- fit: In Runtime._decide_laya, set self.laya.config.short_format = os.environ.get('DOMPILOT_LAYA_SHORT')=='1'; laya_adapter.decide already passes short_format into build_request. Nothing else changes.
- gain: CLICK with 30 options: 721 -> 419 tokens, about 1.9 s -> 0.95 s (2.0x). TYPE: 447 -> 145 tokens, about 1.1 s -> 0.36 s (2.8x). With int8 on top: about 0.7-0.9 s and 0.3 s.
- risks: This is the main accuracy risk: laya-browser always saw the rules during training, so removing them changes its input. Accuracy can only be judged by measuring it (live suites, E26 paired steps, 16 tasks). If it drops, keep the rules and take this gain from the Kaggle fine-tune, which trains without them.
- sources: tokens.py on live pages: the rules are 318-322 of 447-832 tokens; short = 145-562 tokens, bench.py: 145 tokens 0.36 s, 450 tokens 1.0 s, 720 tokens 1.9 s, D:\re-light\minor-project\dompilot\laya_model.py build_request(short=True), RESEARCH E29/H28

### Smaller shortlist (30 -> 20 or 15 options) once the rules are gone (small)
- idea: Without the rules text, the option labels are most of the sequence. Scoring 15-20 options instead of 30 removes about 100-190 tokens per question.
- fit: Change runtime.LAYA_SHORTLIST_K (and laya.config.max_options), or pick K adaptively: K=15 when the top shortlist scores are clearly ahead, else 30.
- gain: About 1.2-1.4x more on CLICK lines with the short format (419 -> ~280 tokens).
- risks: The right element may fall out of the shortlist on paraphrased commands (word-overlap scoring). Check Recall@15/20 with shortlist.py --study, plus the live suites.
- sources: tokens.py: 30 options = 277-375 tokens (about 9-12 tokens each), D:\re-light\minor-project\dompilot\shortlist.py --study (Recall@k), RESEARCH E29 (shortlist 25: same picks 5/5)

### Faster model load: build empty, assign weights, keep the embedding in fp16 (medium)
- idea: load_laya first fills all 322M weights with random values, then converts the fp16 checkpoint to fp32 and copies it in, about 3 GB at peak. Instead: build the model empty (no allocation), load the weights directly, and keep the 197M-row embedding table in fp16 as it is on disk, converting only the rows each call uses. Results are bit-identical because the checkpoint is fp16 anyway.
- fit: In load_laya, build under `with torch.device('meta'):`, then call load_state_dict(state_fp32, strict=False, assign=True), re-create the non-persistent rotary buffers and `temperature`, and swap encoder.embeddings.tok_embeddings for a small module holding the fp16 weight that returns F.embedding(ids, w16).float(). Optionally cache a pre-converted local file.
- gain: Load time from about 80 s to an estimated 20-35 s (at least 11-15 s of init removed, plus less memory paging). RAM down about 0.4 GB, or about 0.7 GB with int8.
- risks: With assign=True, buffers that are not in the checkpoint (rotary inv_freq, temperature) need re-initialising. Verify the logits are bit-identical on a fixed input before and after (load the real model only when RAM allows).
- sources: measured: default random init of the 127M non-embedding params 11.1 s vs 0.07 s on the meta device; nn.Embedding(256000,768) init 2.0 s and 0.79 GB, D:\re-light\minor-project\RESEARCH.md E32 (import 17-26 s + load 58-64 s), D:\re-light\minor-project\dompilot\laya_model.py load_laya

### Thread count (8 = all physical cores), supervised test only (small)
- idea: Speed scaled well from 4 to 6 threads. 8 threads (one per physical core, no hyper-threading) may add 10-25%, but it competes with the browser and with the laptop's 15 W heat limit.
- fit: Env DOMPILOT_THREADS=8. Test only with Prakash present, on mains power, watching temperature. Never use 16.
- gain: 0-25% (unmeasured).
- risks: Laptop shutdown (seen before). It also slows the browser running at the same time. Run-to-run noise on this chip is ±10-15%, so compare interleaved runs.
- sources: bench.py: 720 tokens 3.1 s at 4 threads vs 1.9 s at 6; matrix-multiply speed 99 -> 160 GFLOPS (MKL), 169 -> 203 (OpenBLAS), D:\re-light\minor-project\dompilot\runtime.py (DOMPILOT_THREADS default 6: the laptop shuts down when every core runs flat out)

### ONNX Runtime or OpenVINO with fused attention and int8 (later, only if still needed) (large)
- idea: A straight export wastes about 31% of its time in ops the exporter adds around attention. Exporting with a custom attention (no mask on full layers for single-sequence calls, an additive mask on sliding layers, or ONNX Runtime's com.microsoft.MultiHeadAttention) removes that waste and uses ONNX Runtime's faster matrix multiply plus its int8. OpenVINO with fully static int8 and SmoothQuant has been done for mmBERT (optimum-intel does not support the architecture, so it needs openvino.convert_model).
- fit: A new export script plus an alternative LayaBrowserModel.forward backend chosen by env. The head needs PyTorch's MHA fast path turned off at export (torch.backends.mha.set_fastpath_enabled(False)). Calibrate static int8 on DOMPilot's own Laya inputs (live cases, traces).
- gain: Estimated 1.2-1.4x over PyTorch fp32, about the same as PyTorch int8. OpenVINO static int8 might reach 1.5-2x (unmeasured here).
- risks: New dependencies (onnx/onnxruntime or openvino), a second code path to keep in sync with laya_model.py, more accuracy loss with static activation scales on an outlier-heavy encoder, and the export has to work for every input length.
- sources: ort_bench.py / ort_prof.py: whole exported model 0.98x fp32, 0.94-0.97x int8; Where 24% + IsNaN 7.5% of time; ORT matrix multiply 201 vs 160 GFLOPS, https://onnxruntime.ai/docs/performance/transformers-optimization.html, https://huggingface.co/onnx-community/ModernBERT-base-ONNX/tree/main/onnx, https://huggingface.co/stellars/mmBERT-base-openvino-int8, https://sbert.net/docs/cross_encoder/usage/efficiency.html

### Rejected or deferred after measurement or reading (small)
- idea: - bf16: no hardware support on Zen 2, measured 8-9x slower.
- Batching plan lines: no gain, because this CPU is compute-bound (cost is linear in tokens), and plan lines depend on the page changing between them. For verb-less commands, running the 3 questions one by one without padding saves ~20%.
- Caching a shared prefix: not possible exactly, because every token attends to every other token in the 8 full-attention layers. PreTTR/DeFormer-style caching (4.3-42x in their papers) needs retraining.
- Early exit (DeeBERT/PABEE) and token pruning (PoWER-BERT, LTP): need training.
- Vocabulary trimming: saves RAM (~0.7 GB) and load time but no decision time, since the embedding is only looked up. Here the fp16 embedding gives the RAM saving exactly.
- torch.compile: needs Visual Studio Build Tools (MSVC); likely 1.1-1.3x on the ~15% of time in small ops.
- Sliding-window attention kernel and oneDNN fp32: no end-to-end gain.
- Computing only the [MASK] positions in the last head layer: exact, but about 5%.
- fit: No code changes now. For the Kaggle fine-tune (H28): train without the rules text, and consider distilling to about 11 layers (~2x) or LayerDrop, so a later student model can be smaller.
- gain: n/a (avoids wasted effort). Possible later: about 2x from a distilled student, via the Kaggle fine-tune.
- risks: None now. The distillation ideas would need GPU time and new accuracy tests.
- sources: bench.py (bf16 0.11-0.13x; batch 6x860 = 6.1x one sequence; hand-written sliding-window attention 0.83-1.07x), ab.py (oneDNN fp32 Linear 0.91-1.03x end to end despite 1.2-1.57x on single matrix multiplies), https://docs.pytorch.org/tutorials/prototype/inductor_windows.html (torch.compile on Windows CPU needs MSVC; no cl.exe here), https://arxiv.org/abs/2004.14255 (PreTTR), https://arxiv.org/abs/2005.00697 (DeFormer), https://arxiv.org/abs/2001.08950 (PoWER-BERT), https://arxiv.org/abs/2004.12993 (DeeBERT), https://arxiv.org/abs/2006.04152 (PABEE), https://arxiv.org/abs/2305.15020 (vocabulary trimming), https://arxiv.org/abs/2311.09709, https://arxiv.org/abs/2509.06888 (mmBERT)

## Recommendations

1. Instrument first. Log every Laya call's sequence lengths (sum and max over its questions), ms, number of questions or chunks, and the path taken (exact / memory / cache / skip / model) into plan_lang stats and runs/<id>/trace.json. Extend tests/laya_speed.py to run arms interleaved: 6 or more rounds per arm, report median and range plus tokens per decision, and print whether each arm's pick matches arm A. The chip's run-to-run noise is ±10-15%, so only interleaved A/B counts.

2. Ship the exact skips (no model change): (a) defer at once for a CLICK that shares no word with any candidate, (b) exact-label duplicate groups for `next`/`near` plus SELECT by exact option, (c) cache logits for identical inputs in LayaBrowserModel.predict. Each gets an env switch for A/B, like DOMPILOT_EXACT. Test: tests/test_plan_lang.py and tests/test_laya_adapter.py with new cases (the no-overlap defer still makes `if found` False and `click next` raise StepFailed). Re-run laya_gates.py: the same 92 verdicts, with every no-overlap CLICK probe at ~0 ms. Then 16 tasks via compare_modes, interleaved on/off. Pass if 16/16 verified (or the same misses), fewer Laya calls per task, and DOMPilot ms per task down.

3. int8 encoder (DOMPILOT_INT8=1 in load_laya). Accuracy gate: live_cases.json and live_cases_fresh.json at least 24/25 and 20/21; at least 98% of the 92 gate probes give the same pick as fp32; E26 paired steps (laya_eval.py, the same 115 Cross-Task steps), McNemar vs fp32 not significantly worse (p >= 0.05). Speed gate: at least 1.25x in interleaved laya_speed.py. Adopt as default only if both pass.

4. Short format on the current checkpoint (DOMPILOT_LAYA_SHORT=1): the same three accuracy gates plus 16 tasks interleaved against v5. Expect sequences 40-67% shorter and 2.0-2.8x per decision. If accuracy drops, keep v5 for laya-browser, record the result as an RESEARCH.md experiment (hypothesis first), and make the Kaggle fine-tune (H28) the way to get this gain, since it already trains without the rules.

5. With the short format adopted (laya-browser or fine-tune), test LAYA_SHORTLIST_K = 20 and 15. Gate on shortlist.py --study recall@k (val, step and paraphrase commands) within 1 point of k=30, plus the live suites. Expect another 1.2-1.4x on CLICK lines.

6. Load time and RAM. In load_laya: build on the meta device, load with assign=True, re-create the rotary and temperature buffers, keep the embedding in fp16 and convert only the rows each call needs. Check the logits are bit-identical to the current loader on 3 fixed requests. Measure with tests/probe_load.py: target 30 s or less (from about 80 s) and 0.4 GB or more less RAM (0.7 GB with int8).

7. Thread test, only with Prakash present and on mains power: DOMPILOT_THREADS=6 vs 8, interleaved in laya_speed.py. Adopt 8 only if at least 15% faster with no thermal shutdown and the browser still responsive. Never 16.

8. Only if decisions are still too slow after steps 2-5: an ONNX Runtime export with custom attention (no Where/IsNaN; MultiHeadAttention or an additive sliding mask) plus int8, or OpenVINO static int8 with SmoothQuant calibrated on DOMPilot's own inputs. Same accuracy gates; adopt only if at least 1.2x over PyTorch int8.

9. For each step, add an RESEARCH.md entry (question, hypothesis written before the result, setup, result with McNemar or interleaved medians, conclusion, decision), and update the hypothesis table, PROGRESS.md and HANDOFF §4 when a default changes. Do not adopt bf16, batching, oneDNN fp32, the hand-written sliding-window attention, or torch.compile: they were measured or found unhelpful on this CPU.
