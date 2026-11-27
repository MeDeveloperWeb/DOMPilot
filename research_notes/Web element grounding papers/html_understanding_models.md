# HTML/DOM understanding models, small fine-tuned web agents, and planner/executor splits

Scope: papers on models that read HTML/DOM, how they encode a page or element, how small they can be, and whether separating planning from grounding/execution helps. Mind2Web/MindAct, WebLINX, SeeAct, Pasupat 2018, generic cross-encoder/MiniLM/BERT papers and calibration are out of scope; they appear here only as baselines quoted inside other papers.

DOMPilot reference point: each element is one flattened line `[i] role "label"`. A MiniLM-L6 cross-encoder (22.7M params) scores (step instruction + "Previous: last 4 actions", element) pairs. It is trained on Mind2Web, runs on CPU, and gets its step commands from an LLM planner.

---

## Q0. Paper-by-paper notes (problem, representation, size, data, results, what to borrow)

### Takeaway
Two kinds of paper are relevant. HTML-reading LMs (Gur 2022/2023, HTML-T5, WebGUM, MarkupLM, DOM-LM) show that markup structure and HTML-specific pretraining help, but their gains come from multi-hundred-million to 3B-parameter models reading raw or snippet HTML. The most direct evidence on element representation for Mind2Web-style element ranking is Dual-VCR (CVPR 2024): adding the text of about 5 neighbouring elements to each candidate raised a DeBERTa-base ranker's Recall@1 from 25.4 to 37.3. Planner/executor papers (WebAgent, Plan-and-Act, UGround/SeeAct-V) show large gains from splitting the work. They also show that the planner has to be aligned with the executor and allowed to replan.

### Cited Findings

#### 1. "Understanding HTML with Large Language Models" (Gur et al.)
- **Bibliographic (verified):** Izzeddin Gur, Ofir Nachum, Yingjie Miao, Mustafa Safdari, Austin Huang, Aakanksha Chowdhery, Sharan Narang, Noah Fiedel, Aleksandra Faust (Google Research). Findings of EMNLP 2023, pp. 2803–2821, DOI 10.18653/v1/2023.findings-emnlp.185, arXiv 2210.03945 (first posted Oct 2022). There was also an ICLR 2023 workshop version — [ACL Anthology](https://aclanthology.org/2023.findings-emnlp.185); [arXiv](https://arxiv.org/abs/2210.03945); [mlanthology ICLRW](https://mlanthology.org/iclrw/2023/gur2023iclrw-understanding)
- **Problem:** Can general pretrained LLMs, fine-tuned on raw HTML, do three HTML tasks? (a) Semantic classification of a form element into 66 role categories (e.g., username, email, password_new), using 28K labelled examples from real shopping sites. (b) Description generation: extract an element's label text, using 85K examples built from 100 CommonCrawl WARC files (April 2019); the gold label is the `<label for=...>` text. (c) MiniWoB navigation from 12K demos over 62 tasks, evaluated on the 48 tasks shared by all compared models — [arXiv](https://arxiv.org/abs/2210.03945)
- **Representation:** Raw HTML as plain text tokens, with "minimal preprocessing and no custom tree architecture." For tasks (a) and (b), the input is an element-centric snippet. The procedure starts at the salient element and walks up its ancestors. It stops when the new root's share of new descendants, or its height, exceeds a limit. The salient element is marked with a special attribute, `target`. For (b), `<label>` tags were replaced at random with div/span/a/label so models could not shortcut on the `for` attribute. MiniWoB uses the full page HTML plus concatenated history of past (action, instruction, HTML). T5/LaMDA inputs were 512 tokens. For PaLM-540B few-shot only, svg/path/img/iframe elements and `class` attributes were stripped — [arXiv](https://arxiv.org/abs/2210.03945)
- **Model sizes:** Encoder-decoder T5-base (250M), T5-large (800M), T5-3B. Decoder-only LaMDA-1B, PaLM-8B, PaLM-62B (PaLM-540B few-shot only). Encoder-only MobileBERT (24.6M), ALBERT-XL (58.9M), and BERT variants from 38.7M to 335.2M — [arXiv](https://arxiv.org/abs/2210.03945)
- **Headline results, semantic classification (test/dev accuracy):** WebC-PaLM-62B 88.7/90.5 (best). WebC-T5-3B 87.7/90.3. WebC-T5-large 87.0/89.3. Without LM pretraining (same architecture trained from scratch), T5-3B scored 77.2/73.8 and PaLM-8B 73.3/70.1 — [arXiv](https://arxiv.org/abs/2210.03945)
- **Encoder-only results, semantic classification (test/dev):** MobileBERT 24.6M: 78.1/77.7. ALBERT-XL 58.9M: 83.5/83.1. BERT-smallest 38.7M: 84.4/83.6. BERT-small 52.8M: 84.4/85.2. BERT-medium 67M: 85.2/84.5. BERT-base 109.5M: 83.9/84.8. BERT-large 335.2M: 84.1/85.8. No encoder-only results were reported for navigation or description generation — [arXiv](https://arxiv.org/abs/2210.03945)
- **Description generation (WebD-T5-3B):** test accuracy 84 / BLEU 90.8 / ROUGE-1 90.9, versus 57.4 accuracy for a "closest description" heuristic — [arXiv](https://arxiv.org/abs/2210.03945)
- **MiniWoB (48 tasks, 12K demos), success rate:** WebN-T5-3B 51.8%, WebN-LaMDA-1B 48.8%, WebN-T5-large 46.4%. Without pretraining: T5-3B 11.1%, LaMDA-1B 15.6%. The paper claims a 16% improvement over CC-Net (SL), which was trained on 2.4M demos (">192x" less data). The abstract says "50% more tasks"; the fetched text does not reconcile the two framings — [arXiv](https://arxiv.org/abs/2210.03945); [ACL Anthology](https://aclanthology.org/2023.findings-emnlp.185)
- **Representation ablations:** Snippet size (WebC-T5-3B, test/dev): 25%/3 → 87.7/90.3; 50%/4 → 89.3/89.2; 300%/5 → 87.8/88.8; 500%/7 → 75.8/74.5. Too much surrounding context costs more than 10 points. Removing HTML closing tags (less structure) dropped WebN-T5-3B to 45.4% (about −6 points). Removing action history lowered success by about 6.4% on average across LLMs — [arXiv](https://arxiv.org/abs/2210.03945)
- **Error analysis (T5-3B, 50 dev errors):** 30% "not enough information in the snippet", 10% email/username ambiguity, 8% "nearby text misleading", 12% incorrect annotation. The paper names `type="email"` and `id="uName"` as cues the model uses besides label text — [arXiv](https://arxiv.org/abs/2210.03945)
- **Size and architecture findings:** Encoder-decoder T5 was best across tasks. The authors attribute this to bidirectional attention, but that is their hypothesis, not a tested result. Gains from scale are sub-linear. WebC-T5-large is "competitive" with much larger models and runs at about 700 Hz versus about 30 Hz for PaLM-62B. With 1,000 samples, WebC-T5-3B beat a non-pretrained T5-3B trained on all the data — [arXiv](https://arxiv.org/abs/2210.03945)
- **Borrow for DOMPilot:** (1) Encoders under 70M reach 78–85% on an element-role task where 0.8–3B T5s reach 87–88%. The 24.6M MobileBERT is the weakest at 78.1, which roughly matches DOMPilot's 22.7M scale. (2) Errors come from snippets lacking information and from confusable fields, which are fixed by attributes such as `type`/`id`. Adding `type=` to input lines is cheap. (3) Keep the action history; removing it cost about 6 points.

#### 2. "A Real-World WebAgent with Planning, Long Context Understanding, and Program Synthesis" (Gur et al.) — HTML-T5
- **Bibliographic (verified):** Izzeddin Gur, Hiroki Furuta, Austin Huang, Mustafa Safdari, Yutaka Matsuo, Douglas Eck, Aleksandra Faust (Google DeepMind / University of Tokyo). ICLR 2024 (Oral), arXiv 2307.12856 — [arXiv](https://arxiv.org/abs/2307.12856); [ICLR 2024 oral page](https://iclr.cc/virtual/2024/oral/19785)
- **Problem:** Real websites have open-ended action spaces and HTML of roughly 7K–14K tokens (simulators are about 0.5K), and a single LLM fails on them — [arXiv](https://arxiv.org/abs/2307.12856)
- **Planner/executor split:** HTML-T5 is a small, domain-specific model that reads the whole HTML. Each step, it (a) predicts the next natural-language sub-instruction (planning) and (b) outputs `data-ref` ids of relevant elements (summarization into a snippet). Flan-U-PaLM (540B) then few-shot generates a Python/Selenium program from the sub-instruction and the snippet, e.g. selector `[data-ref="175"]`. The loop runs until an end sub-instruction — [arXiv](https://arxiv.org/abs/2307.12856)
- **Representation:** Raw HTML with irrelevant tags (`<script>`, `<meta>`) removed and attributes such as id, type and value kept. Input = instruction + sub-instruction history + HTML, with up to 16K tokens at fine-tuning — [arXiv](https://arxiv.org/abs/2307.12856)
- **HTML-T5 model:** LongT5-style encoder with local (radius 127) and transient-global (block 16) attention and a dense decoder. Pretrained with long-span denoising (span means μ∈{8,64}, 15% masking, 4096 input tokens) on 3.41M HTML subtrees around `<label>` elements from 100 CommonCrawl WARC files. Sizes Base/Large/XL; parameter counts were not captured in my read (presumably LongT5 sizes — unverified) — [arXiv](https://arxiv.org/abs/2307.12856)
- **Training data:** Self-experience supervision. Scripted planning/summarization plus prompted program synthesis produce episodes, and failures are filtered by environment feedback: 260 (real estate), 230 (social media) and 410 (map) episodes, with 20 test instructions per site — [arXiv](https://arxiv.org/abs/2307.12856)
- **Real-world success/score (Table 1):**

  | Method | Real estate | Social media | Map |
  |---|---|---|---|
  | Flan-U-PaLM alone | 10.0 / 55.3 | 20.0 / 25.0 | 10.0 / 51.3 |
  | + planning only | 50.0 / 79.5 | 20.0 / 38.3 | 30.0 / 73.8 |
  | + summarization only | 0.0 / 45.7 | 25.0 / 62.1 | 15.0 / 46.3 |
  | WebAgent (both) | 65.0 / 87.6 | 70.0 / 85.8 | 80.0 / 93.8 |

  About 70% of real-estate failures are planning errors — [arXiv](https://arxiv.org/abs/2307.12856)
- **MiniWoB++ (56 tasks, 12K demos):** WebN-T5-XL 48.4%. LongT5 Base/Large/XL 53.8/56.3/60.4%. HTML-T5 Base/Large/XL 57.0/60.8/67.1%. With 347K demos: Flan-T5-XL 75.5%, Flan-T5-XXL 79.0%, HTML-T5-XL 85.6% — [arXiv](https://arxiv.org/abs/2307.12856)
- **Mind2Web (Ele. Acc / Op F1 / Step SR / SR), HTML-T5-XL fine-tuned:** cross-task 60.6/81.7/57.8/10.3, cross-website 47.6/71.9/42.9/5.6, cross-domain 50.2/74.9/48.3/5.1. MindAct Flan-T5-XL: 55.1/75.7/52.0/5.2, 42.0/65.2/38.9/5.1, 42.1/66.5/39.6/2.9 — [arXiv](https://arxiv.org/abs/2307.12856)
- **Ablations:** Attention type matters more than length. On MiniWoB++ Base: Flan-T5 dense 34.0/35.3% (L=2048/4096), LongT5 local 43.4/44.0%, LongT5 local+global 53.1/53.6%. Removing HTML denoising pretraining: 57.0% → 53.8% on MiniWoB, and real-estate planning accuracy 82.46 → 78.07. Model size barely changes planning accuracy: HTML-T5-Base 82.46, Large 83.63, XL 83.92 — [arXiv](https://arxiv.org/abs/2307.12856)
- **Borrow for DOMPilot:** Planning is the largest single gain (10% → 50% on real estate), and most remaining errors are planning errors. Note that WebAgent's planner reads the page HTML each step; DOMPilot's planner should likewise see the page, or at least the element list, rather than planning blind. Element selection (summarization) alone did not help without planning.

#### 3. "MarkupLM: Pre-training of Text and Markup Language for Visually Rich Document Understanding" (Li et al.)
- **Bibliographic (verified):** Junlong Li, Yiheng Xu, Lei Cui, Furu Wei (SJTU / Microsoft Research Asia). ACL 2022 (Volume 1: Long Papers), pp. 6078–6087, anthology ID 2022.acl-long.420, arXiv 2110.08518 — [ACL Anthology](https://aclanthology.org/2022.acl-long.420); [arXiv](https://arxiv.org/abs/2110.08518)
- **Problem:** Web-page understanding (QA, attribute extraction) using markup structure instead of rendered layout or screenshots — [arXiv](https://arxiv.org/abs/2110.08518)
- **Representation:** Text tokens plus an XPath embedding per token. The XPath is split into (tag, subscript) units per level. Tag and subscript embeddings are summed per level, levels are concatenated (max depth 50, unit dim 32, tag vocabulary 216, subscript vocabulary 1,001), and an FFN projects the result to hidden size. A 1D position embedding is also used. There is no visual input; the XPath embedding replaces LayoutLM's 2D layout embedding — [arXiv](https://arxiv.org/abs/2110.08518)
- **Pretraining:** Masked markup-language modelling, node relation prediction (self/parent/child/sibling/ancestor/descendant/other), and title-page matching, on 24M English Common Crawl pages. Initialized from RoBERTa, Base and Large variants. The paper text I read gives no parameter counts — [arXiv](https://arxiv.org/abs/2110.08518)
- **Results (WebSRC dev, EM/F1/POS):** MarkupLM-Base 68.39/74.47/87.93 versus text-only RoBERTa-Base 52.32/63.19/80.93. MarkupLM-Large 74.43/80.54/90.15 versus RoBERTa-Large 58.50/70.13/83.31. SWDE page-level F1 with k=1 seed site: Base 82.11, Large 85.71; k=5: 95.89 / 97.37 — [arXiv](https://arxiv.org/abs/2110.08518)
- **Ablations (WebSRC, 1M pages, BERT init):** MMLM alone EM 54.29, all three objectives EM 59.56. More pretraining data matters: RoBERTa init with 1M pages gives EM 61.48, with 24M pages EM 68.39. There is no ablation that removes only the XPath embedding — [arXiv](https://arxiv.org/abs/2110.08518)
- **Borrow for DOMPilot:** Tree position (XPath) plus markup pretraining gave about +16 EM over text-only on QA. However, it required a custom embedding and 24M-page pretraining, and was not tested on element selection for actions. A cheap text-only proxy, such as a short ancestor tag path or ancestor text in the element line, is untested by this paper.

#### 4. "DOM-LM: Learning Generalizable Representations for HTML Documents" (Deng et al.)
- **Bibliographic:** Xiang Deng, Prashant Shiralkar, Colin Lockard, Binxuan Huang, Huan Sun. arXiv 2201.10608 (25 Jan 2022). **No peer-reviewed venue found.** The PDF header shows an ACM template placeholder ("Woodstock '18"), so treat it as a preprint — [arXiv](https://arxiv.org/abs/2201.10608)
- **Representation:** Each DOM node is "a concatenation of its HTML tag, attribute markups and textual content." `<script>`/`<style>` are removed and class/id are kept. Learned position embeddings are added to word embeddings: node index, parent index, sibling index, depth, tag, and token position. Long pages are split into subtrees by a token-budget/expansion/stride procedure that keeps tree context — [arXiv](https://arxiv.org/abs/2201.10608)
- **Model/data:** RoBERTa-Base (12 layers, 768 hidden), further pretrained with token and whole-node masking on SWDE (124,291 pages, 80 sites) — [arXiv](https://arxiv.org/abs/2201.10608)
- **Results:** SWDE zero-shot attribute extraction F1 with 5 seed sites: RoBERTa-Base 65.0, structure-aware RoBERTa without extra pretraining 69.0, DOM-LM 77.5. With 2 seeds: 45.2 / 50.2 / 69.9. WebSRC dev EM/F1: DOM-LM 69.7/73.9 versus text-only T-PLM 52.1/61.6. Few-shot OpenIE pair F1 (Movie/University): DOM-LM 87.5/77.5 versus RoBERTa-Base 83.0/68.6 — [arXiv](https://arxiv.org/abs/2201.10608)
- **Ablations:** None isolate tag vs attributes vs tree positions. The only decomposition is text-only → +structure → +structure pretraining, shown above — [arXiv](https://arxiv.org/abs/2201.10608)
- **Borrow for DOMPilot:** Structure (tag, attributes, tree position) adds +4 F1 without pretraining and +12.5 F1 with it in zero-shot extraction. Of that, the tag and class/id attributes can be added to a flattened text line with no architecture change.

#### 5. WebGUM — "Multimodal Web Navigation with Instruction-Finetuned Foundation Models" (Furuta et al.)
- **Bibliographic (verified):** Hiroki Furuta, Kuang-Huei Lee, Ofir Nachum, Yutaka Matsuo, Aleksandra Faust, Shixiang Shane Gu, Izzeddin Gur. ICLR 2024, arXiv 2305.11854 — [arXiv](https://arxiv.org/abs/2305.11854); [ICLR 2024 poster](https://iclr.cc/virtual/2024/poster/18215)
- **Representation:** Raw HTML as text (4096-token input) plus screenshots. A ViT-B16 encodes the 2 most recent screenshots into 392 visual tokens, which the Flan-T5 encoder reads together with the HTML tokens. The action is free text: click/type, selector, text — [arXiv](https://arxiv.org/abs/2305.11854)
- **Model sizes:** Flan-T5 Base 220M / Large 770M / XL 3B / XXL 11B. Multimodal Base 310M, Large 860M, XL 3B — [arXiv](https://arxiv.org/abs/2305.11854)
- **Data:** 347K MiniWoB++ episodes (346,827 episodes, 867,277 steps), plus 54K Synapse demos for 401K total. Separate fine-tuning on Mind2Web train — [arXiv](https://arxiv.org/abs/2305.11854)
- **Headline results:** MiniWoB++ 94.2% (HTML+image, XL, 401K) versus WebN-T5 48.4%, CC-Net (SL+RL) 93.5%, human 93.5%, RCI (GPT-4) 94.0%, Synapse 98.5%. WebShop: 45.0% success / 67.5 score versus ReAct (PaLM-540B) 40.0 / 66.6. Mind2Web WebGUM-XL (Ele. Acc / Op F1 / Step SR / SR): cross-task 57.2/80.3/53.7/8.5, cross-website 45.3/70.9/41.6/5.2, cross-domain 43.9/72.2/41.4/3.2 — [arXiv](https://arxiv.org/abs/2305.11854)
- **Version conflict:** The arXiv v4 abstract says MiniWoB improves on the previous best offline method by "45.8%"; an aminer listing of the ICLR version says "31.9%" — [arXiv](https://arxiv.org/abs/2305.11854); [aminer](https://aminer.org/pub/646aecaad68f896efa05a817/multimodal-web-navigation-with-instruction-finetuned-foundation-models)
- **Ablations (MiniWoB++):** HTML-only versus HTML+image: XL 88.7% vs 94.2%, Base 57.2% vs 66.1%. White images still give 90.9% and random screenshots 92.2%, so part of the "image" gain is not task-specific visual content. Model size, HTML-only: Base 57.2 / Large 72.4 / XL 75.5 / XXL 79.0. HTML+image: 66.1 / 77.4 / 80.3. These appear to be at 347K data, while the 88.7/94.2 pair is at 401K; my reading of the setting is unverified. Data size barely matters for Base HTML-only: 2.8K 55.7%, 68K 56.3%, 347K 57.2%. HTML perturbation robustness (Top/Bottom/Coordinates): WebN-T5 24.7/42.8/6.4, WebGUM-HTML 53.6/48.0/39.8 — [arXiv](https://arxiv.org/abs/2305.11854)
- **Borrow for DOMPilot:** Model capacity mattered more than data volume (Base→Large +15 points HTML-only; 2.8K→347K +1.5 points). Screenshots helped, but control images recovered much of the gain. A CPU, text-only design is defensible.

#### 6. Dual-VCR — "Dual-View Visual Contextualization for Web Navigation" (Kil et al.) — the closest element-representation ablation for Mind2Web-style ranking
- **Bibliographic (verified):** Jihyung Kil, Chan Hee Song, Boyuan Zheng, Xiang Deng, Yu Su, Wei-Lun Chao. CVPR 2024, arXiv 2402.04476 — [arXiv](https://arxiv.org/abs/2402.04476)
- **Representation:** Starts from MindAct-style candidate text (element HTML text + task + previous actions). Adds (a) the text of the M nearest neighbouring elements, by screenshot bounding-box centre distance, with learnable rank-of-distance position embeddings, and (b) candidate visual features (Pix2Struct ViT + RoIAlign) as soft prompts. In the action predictor, each candidate's HTML text is followed by its neighbours' text — [arXiv](https://arxiv.org/abs/2402.04476)
- **Models:** DeBERTa-base ranker (cross-encoder-style candidate scorer) and Flan-T5-base action predictor (Large in appendix), with a frozen Pix2Struct ViT — [arXiv](https://arxiv.org/abs/2402.04476)
- **Ranker recall (Mind2Web, @1/@5/@10/@50):** MindAct-style ranker 25.4/61.0/73.5/88.9. + neighbour text 37.3/70.8/79.3/89.2. + candidate visual 37.1/70.2/79.2/89.1. + neighbour text and visual 38.4/71.6/79.7/90.1 — [arXiv](https://arxiv.org/abs/2402.04476)
- **End-to-end (Ele. Acc / Op F1 / Step SR), MindAct baseline → Dual-VCR (neighbour text) → Dual-VCR (text+visual):** cross-task 42.0/74.9/41.1 → 45.3/78.4/44.5 → 47.0/78.7/46.0. Cross-website 30.7/67.0/30.0 → 32.0/71.5/31.5 → 32.7/72.0/32.5. Cross-domain 31.5/66.6/31.0 → 32.4/72.9/32.0 → 33.2/73.3/32.5. The paper reports an average +3.7 absolute over nine metrics. These are Base-size models, so the absolute numbers are below MindAct-XL — [arXiv](https://arxiv.org/abs/2402.04476)
- **Ablations (cross-task):** With the MindAct predictor, ranker = neighbour text only gives Ele. Acc 44.6 (vs 42.0); candidate visual only 42.5; both 46.0. Neighbour count for the ranker (Ele. Acc): 0 → 42.5, 3 → 45.5, 5 → 46.0, 10 → 45.2, so more is not better. Neighbour source in the predictor: HTML-tree neighbours 43.8 vs screenshot-proximity neighbours 44.4 (baseline 42.0). Feeding the whole HTML document to the predictor drops to 38.6. Five random elements as "neighbours" give 41.5 — [arXiv](https://arxiv.org/abs/2402.04476)
- **Inconsistency:** In Table 9, the "0 neighbours" row reports 46.0, which does not match the 42.0 baseline elsewhere — [arXiv](https://arxiv.org/abs/2402.04476)
- **Borrow for DOMPilot:** This is the strongest evidence for a concrete change. Append the text of 3–5 nearby elements to each element line, e.g. `[i] role "label" | near: "Departure date" "Flights"`. DOM-order or tree neighbours are a CPU-friendly substitute for screenshot proximity: +1.8 vs +2.4 for visual proximity. Random context hurts, so the context must be genuinely local.

#### 7. UGround / SeeAct-V — "Navigating the Digital World as Humans Do: Universal Visual Grounding for GUI Agents" (Gou et al.)
- **Bibliographic (verified):** Boyu Gou, Ruohan Wang, Boyuan Zheng, Yanan Xie, Cheng Chang, Yiheng Shu, Huan Sun, Yu Su. ICLR 2025 (Oral), arXiv 2410.05243 — [arXiv](https://arxiv.org/abs/2410.05243)
- **Planner/grounder split (SeeAct-V):** An MLLM planner (GPT-4/GPT-4o) sees only the screenshot and task and writes a natural-language description of the target element. UGround maps that description to pixel coordinates. No HTML or accessibility tree is used — [arXiv](https://arxiv.org/abs/2410.05243)
- **Model/data:** UGround is a 7B LLaVA-NeXT (Vicuna-1.5-7b-16k). UGround-V1 is Qwen2-VL-based at 2B/7B/72B. Training data is about 10M elements and referring expressions over 1.3M screenshots, about 9M of them from synthetic web data — [arXiv](https://arxiv.org/abs/2410.05243)
- **Results:** ScreenSpot average grounding accuracy: SeeClick 53.4, UGround 73.3, UGround-V1-2B 77.7, V1-7B 86.3, V1-72B 89.4. Multimodal-Mind2Web element accuracy (avg over 3 splits): GPT-4 + HTML "Choice" 42.3; GPT-4 + UGround 44.8; GPT-4o + UGround 46.8; UGround-V1-2B 48.0; V1-7B 49.1. The planner cell is blank for the V1 rows in the table — unverified which planner was used. AndroidControl step accuracy (high/low-level): GPT-4 + text Choice 42.1/55.0; GPT-4o + UGround 48.4/62.4; UGround-V1-2B 50.0/65.0 — [arXiv](https://arxiv.org/abs/2410.05243)
- **Bottleneck:** The authors state that planning errors are the dominant cause of failure across benchmarks; the breakdown is in a figure, with no exact percentages in the text — [arXiv](https://arxiv.org/abs/2410.05243)
- **Borrow for DOMPilot:** This is the same architecture as DOMPilot: a large planner writes an element-level instruction and a small dedicated grounder resolves it. A 2B grounder was within about 1 point of a 7B grounder on Mind2Web element accuracy. Once grounding is decent, planner quality dominates.

#### 8. "Plan-and-Act: Improving Planning of Agents for Long-Horizon Tasks" (Erdogan et al.)
- **Bibliographic (verified):** Lutfi Eren Erdogan, Nicholas Lee, Sehoon Kim, Suhong Moon, Hiroki Furuta, Gopala Anumanchipalli, Kurt Keutzer, Amir Gholami. ICML 2025, arXiv 2503.09572 — [arXiv](https://arxiv.org/abs/2503.09572)
- **Split:** The Planner (fine-tuned LLaMA-3.3-70B) writes natural-language steps, e.g. "Input 'PPG Paints Arena' as the destination." A separate Executor (also fine-tuned) maps each step plus HTML to actions. Synthetic plan annotations are generated for ground-truth trajectories — [arXiv](https://arxiv.org/abs/2503.09572)
- **WebArena-Lite success rate (%) (Base Executor / +Finetuning / +Synthetic Traj.):**

  | Planner | Base Executor | + Finetuning | + Synthetic Traj. |
  |---|---|---|---|
  | No planner | 9.85 | 36.36 | 36.97 |
  | Base planner | 14.21 | 17.16 | 23.63 |
  | + Finetuned planner | 22.42 | 16.36 | 20.60 |
  | + Synthetic plans | 24.24 | 27.28 | 30.30 |
  | + Plan expansion | 27.10 | 38.18 | 39.40 |
  | + Targeted augmentation | 29.63 | 42.42 | 43.63 |
  | + Dynamic replanning | 44.24 | 48.48 | 53.94 |
  | + CoT (full system) | – | – | 57.58 |

  The text says a planner raises the base executor "from 9.85% to 29.63%"; the table shows 29.63 only after several planner improvements, so the text and table disagree — [arXiv](https://arxiv.org/abs/2503.09572)
- **Small models:** With CoT, LLaMA-3.1-8B reaches 53.33 and QwQ-32B 54.88 on WebArena-Lite, versus 57.58 for 70B. WebVoyager (text-only): 58.08 (8B), 81.36 (QwQ-32B). Full WebArena: 45.7 (70B), 48.15 (QwQ-32B) — [arXiv](https://arxiv.org/abs/2503.09572)
- **Borrow for DOMPilot:** An off-the-shelf planner made a fine-tuned executor worse: 36.36 with no planner versus 17.16 with a base planner. Planner steps must match the step style the executor was trained on. Replanning after each action was the largest single gain: +14.6 points with the base executor. DOMPilot should (a) prompt the planner with Mind2Web-style step examples and (b) re-plan after observing the new page.

#### 9. AgentOccam — "A Simple Yet Strong Baseline for LLM-Based Web Agents" (Yang et al.)
- **Bibliographic:** Ke Yang, Yao Liu, Sapana Chaudhary, Rasool Fakoor, Pratik Chaudhari, George Karypis, Huzefa Rangwala. arXiv 2410.13825 (v2 May 2025). The arXiv page I read shows no venue; I believe it appeared at ICLR 2025, but that is **unverified** — [arXiv](https://arxiv.org/abs/2410.13825)
- **Representation changes:** The observation (accessibility tree) is condensed in four ways. (a) Descriptive static text is merged into interactive elements that share its label. (b) Tables/lists become Markdown. (c) For history, only "pivotal" nodes and their ancestors, siblings and descendants are replayed. (d) Scrolling is removed and the full page is given — [arXiv](https://arxiv.org/abs/2410.13825)
- **Incremental ablation (WebArena 190-task dev subset, GPT-4-Turbo / Gemini-1.5-Flash SR%):** vanilla 14.2/11.6; + action-space reduction 25.8/23.2; + disable scrolling 30.0/24.2; + observation optimization 34.7/30.0; + selective history 36.8/32.1; + planning 44.2/33.7. On the full 812 tasks, AgentOccam scores 43.1% versus 16.5% for the WebArena baseline replication — [arXiv](https://arxiv.org/abs/2410.13825)
- **Borrow for DOMPilot:** Folding nearby descriptive text into the interactive element's label is worth +4.7 points for GPT-4-Turbo. It is the same idea as DOMPilot's label fallback chain, and supports extending the label with nearby static text.

#### 10. CC-Net — "A Data-Driven Approach for Learning to Control Computers" (Humphreys et al.)
- **Bibliographic:** Peter Humphreys, David Raposo, Toby Pohlen, Gregory Thornton, Rachita Chhaparia, Alistair Muldal, Josh Abramson, Petko Georgiev, Adam Santoro, Timothy Lillicrap (DeepMind). arXiv 2202.08137. The page lists "ICML" as a keyword; ICML 2022 is my understanding, **not verified on the page** — [arXiv](https://arxiv.org/abs/2202.08137)
- **Representation:** Pixels plus a flat DOM element list. Each element has a reference id, text, input text, class, state, position, focus, and an "interacted" flag. A small custom transformer reads it: 8-layer, 512-dim multimodal transformer plus LSTM. Trained on more than 2.4M human demos over 104 MiniWoB++ tasks (about 6,300 hours) — [arXiv](https://arxiv.org/abs/2202.08137)
- **Ablation:** Removing DOM input causes roughly a 75% performance drop, while removing pixels is "less deleterious" (exact per-condition numbers are only in a figure). WebGUM's table lists CC-Net (SL+RL) at 93.5% on MiniWoB++ — [arXiv](https://arxiv.org/abs/2202.08137); [WebGUM arXiv](https://arxiv.org/abs/2305.11854)
- **Borrow for DOMPilot:** Structured DOM fields (text, class, state, position) carry most of the signal. A flat element list (DOMPilot's design) is enough when the element fields are rich.

#### 11. "Revisiting Observation Reduction for Web Agents" (Enomoto et al., NEC) — recent, preprint
- **Bibliographic:** Masafumi Enomoto, Ryoma Obara, Haochen Zhang, Masafumi Oyamada. arXiv 2605.29397, 28 May 2026, preprint (not peer-reviewed) — [arXiv](https://arxiv.org/abs/2605.29397)
- **Finding:** When one element feature type is removed from an observation-reduction scorer, the "coverage" drop depends on the benchmark. On WebLINX, element text dominates (59.5% drop when removed), with href 16.7%. On WorkArena, attributes matter more: value 22.0%, id 16.9%, class 10.2%. The source table layout was partly garbled, so treat column assignment with caution. Coverage correlates with end-to-end success (Spearman 0.818 WorkArena, 0.774 WebLINX). Prune4Web weights text 1.0, aria-label/placeholder/name/role 0.8 and class/id 0.5 — [arXiv](https://arxiv.org/abs/2605.29397)
- **Borrow for DOMPilot:** Text is the main signal on open-web data (Mind2Web is closer to WebLINX than to enterprise WorkArena). `value` and `href` are the next attributes worth adding.

### Inferences
- None of the HTML-LM papers tests DOMPilot's exact format (one flattened `role "label"` line per element with a sub-25M cross-encoder). Their findings transfer as direction, not as numbers.
- On element selection specifically, the most transferable evidence is Dual-VCR (local neighbour text) and AgentOccam (merging nearby static text into elements). Both say "add a little local context to each element, not the whole page."

### Gaps
- No paper found that ablates individual attributes (type, name, placeholder, aria-label, href) or ancestor text for element selection on Mind2Web, apart from Mind2Web itself, which is out of scope.
- HTML-T5 and MarkupLM parameter counts were not given in the text I read.
- CC-Net per-condition ablation numbers are figure-only.
- The full-benchmark AgentOccam ablation (Table 17) was not read.

---

## Q1. Which element representations have been shown to help element selection, with numbers from ablations?

### Takeaway
Local context helps; more context past a point hurts. Neighbour text added to each candidate gave the clearest Mind2Web gain: Recall@1 25.4 → 37.3 and cross-task Ele. Acc 42.0 → 44.6–45.3 with Base models. Markup structure (tag, attributes, tree position) beats text-only by large margins on extraction/QA after HTML pretraining (+16 EM WebSRC for MarkupLM; +12.5 F1 zero-shot SWDE for DOM-LM). Screenshots add a few points, but control images recover much of that gain. Action history is worth about 6 points.

### Cited Findings
- **Neighbour text (Mind2Web):** DeBERTa-base ranker Recall@1/5/10/50: 25.4/61.0/73.5/88.9 → 37.3/70.8/79.3/89.2 with the text of 5 nearest neighbours. Cross-task Ele. Acc 42.0 → 44.6 (ranker only) → 45.3 (ranker + predictor) — [Dual-VCR](https://arxiv.org/abs/2402.04476)
- **How many neighbours:** 0/3/5/10 neighbours → Ele. Acc 42.5/45.5/46.0/45.2 — [Dual-VCR](https://arxiv.org/abs/2402.04476)
- **Which neighbours:** HTML-tree neighbours 43.8 vs screenshot-proximity neighbours 44.4 vs none 42.0. Random elements: 41.5. The whole HTML document in the predictor: 38.6 — [Dual-VCR](https://arxiv.org/abs/2402.04476)
- **Snippet context size:** WebC-T5-3B accuracy is 87.7–89.3 for small/medium ancestor snippets and falls to 75.8 test for the largest (500%/7) — [Gur et al. 2023](https://arxiv.org/abs/2210.03945)
- **Structure tokens:** Removing HTML closing tags: MiniWoB 51.8% → 45.4% for WebN-T5-3B — [Gur et al. 2023](https://arxiv.org/abs/2210.03945)
- **History:** Removing action history costs about 6.4% on average on MiniWoB — [Gur et al. 2023](https://arxiv.org/abs/2210.03945)
- **Attributes as cues:** The error analysis names `type="email"`, `id="uName"` and label text as cues; 10% of errors are email/username confusion and 30% are "not enough information in snippet" — [Gur et al. 2023](https://arxiv.org/abs/2210.03945)
- **XPath / tree position + markup pretraining vs text-only:** WebSRC dev EM, Base: 68.39 vs 52.32; Large: 74.43 vs 58.50 — [MarkupLM](https://arxiv.org/abs/2110.08518)
- **Tag + attributes + tree-position embeddings:** SWDE zero-shot (5 seeds) F1: text-only 65.0 → structure 69.0 → structure + pretraining 77.5 — [DOM-LM](https://arxiv.org/abs/2201.10608)
- **Attribute importance depends on site type:** Removing text drops coverage 59.5% on WebLINX, while value/id/class matter more on WorkArena (22.0/16.9/10.2) — [Enomoto et al. 2026](https://arxiv.org/abs/2605.29397)
- **Merging static text into interactive elements + Markdown tables:** +4.7 SR (30.0 → 34.7, GPT-4-Turbo, WebArena dev subset) — [AgentOccam](https://arxiv.org/abs/2410.13825)
- **Screenshots:** MiniWoB++ HTML 88.7% vs HTML+image 94.2% (XL); Base 57.2 vs 66.1. White images give 90.9% and random screenshots 92.2% — [WebGUM](https://arxiv.org/abs/2305.11854)
- **Candidate visual features (Mind2Web ranker):** Recall@1 25.4 → 37.1, but Ele. Acc only 42.0 → 42.5 with the MindAct predictor — [Dual-VCR](https://arxiv.org/abs/2402.04476)
- **DOM vs pixels:** Removing DOM gives about a 75% drop on MiniWoB++; removing pixels is less harmful — [CC-Net](https://arxiv.org/abs/2202.08137)

### Inferences
- **For DOMPilot, in priority order:**
  1. Add a short local-context field, the text of 3–5 DOM-adjacent elements or the nearest heading/label, to each element line.
  2. Add the input `type`, plus `value`/`href`-host where present, to the role field (e.g., `input[email]`).
  3. Keep the "Previous" history.
  4. Skip screenshots.

  Each can be tested as a one-line change to the element string, without changing the model.
- The XPath/tree-embedding gains (MarkupLM, DOM-LM) need custom embeddings plus large HTML pretraining, so they are out of reach for a student CPU project. A textual ancestor path (`form > fieldset`) is a cheap approximation, but no paper here measured it for action grounding.
- The neighbour-count curve (peak at 5, dip at 10) and the snippet-size curve (collapse at the largest size) both warn against dumping whole subtrees into a small model with a short context window.

### Gaps
- No ablation found on Mind2Web that isolates individual attributes or ancestor text for a cross-encoder ranker; only Dual-VCR's neighbour ablation is close.
- No study found of representation choices for models under 50M parameters on web element selection.

---

## Q2. What model sizes are used for grounding/executor models, and how small can they be while staying accurate?

### Takeaway
Published fine-tuned web executors and grounders range from about 25M (encoder baselines) through 220M–3B (T5 family, DeBERTa-base rankers) to 2B–8B (recent grounding models and executors). Below about 50M, accuracy on an HTML element task drops noticeably: 78.1% for 24.6M MobileBERT vs 84–85% for 39–335M BERTs vs 87–88% for 0.8–3B T5. Above about 0.8B, returns diminish. In the planner+grounder setting, a 2B grounder was within about 1 point of a 7B grounder.

### Cited Findings
- **Semantic classification of HTML elements (test accuracy):** MobileBERT 24.6M 78.1; BERT-smallest 38.7M 84.4; BERT-small 52.8M 84.4; BERT-medium 67M 85.2; BERT-base 109.5M 83.9; BERT-large 335.2M 84.1; T5-large 800M 87.0; T5-3B 87.7; PaLM-62B 88.7 — [Gur et al. 2023](https://arxiv.org/abs/2210.03945)
- **Speed:** WebC-T5-large runs at about 700 Hz versus about 30 Hz for WebC-PaLM-62B; T5-large is "competitive" with much larger models — [Gur et al. 2023](https://arxiv.org/abs/2210.03945)
- **HTML-T5 real-estate planning accuracy:** Base 82.46, Large 83.63, XL 83.92, a small gain from size. MiniWoB 57.0/60.8/67.1 — [WebAgent](https://arxiv.org/abs/2307.12856)
- **WebGUM MiniWoB++:** Base 310M 66.1% → Large 860M 77.4% → XL 3B 80.3% (HTML+image). HTML-only Base 57.2 → XXL 79.0 — [WebGUM](https://arxiv.org/abs/2305.11854)
- **Dual-VCR:** A DeBERTa-base ranker plus Flan-T5-base predictor reach 45–47 cross-task Ele. Acc. HTML-T5-XL (3B) reaches 60.6 and MindAct Flan-T5-XL 55.1 — [Dual-VCR](https://arxiv.org/abs/2402.04476); [WebAgent](https://arxiv.org/abs/2307.12856)
- **UGround-V1 grounders on Multimodal-Mind2Web (avg Ele. Acc):** 2B 48.0 vs 7B 49.1. ScreenSpot: 2B 77.7 / 7B 86.3 / 72B 89.4 — [UGround](https://arxiv.org/abs/2410.05243)
- **Plan-and-Act WebArena-Lite with CoT:** 8B 53.33, 32B 54.88, 70B 57.58 — [Plan-and-Act](https://arxiv.org/abs/2503.09572)
- **Pretraining vs data:** Pretraining and capacity matter more than data volume. A non-pretrained T5-3B gets 11.1% on MiniWoB versus 51.8% pretrained. WebGUM Base HTML-only gains only 1.5 points from 2.8K → 347K demos — [Gur et al. 2023](https://arxiv.org/abs/2210.03945); [WebGUM](https://arxiv.org/abs/2305.11854)

### Inferences
- DOMPilot's 22.7M MiniLM-L6 is at the size of the weakest encoder in Gur et al. (MobileBERT, 24.6M, 78.1). Within encoders, going to about 40–67M bought about 6 points, and going further bought nothing. If CPU latency allows, a slightly larger encoder is the cheapest likely accuracy gain. Richer element text (Q1) is the other.
- DOMPilot cannot be compared directly with these numbers, because Gur et al.'s task was role classification and not instruction→element ranking.

### Gaps
- No paper found that reports Mind2Web element accuracy for a sub-50M cross-encoder ranker. Dual-VCR's smallest is DeBERTa-base; MindAct's own small-ranker numbers are out of scope here.

---

## Q3. What evidence exists that splitting planner and executor helps?

### Takeaway
Strong but conditional. In WebAgent, adding a planning model raised real-estate success from 10% to 50%, and the full split reached 65–80%. SeeAct-V's planner + dedicated grounder beat HTML-choice grounding on Mind2Web element accuracy (46.8 vs 42.3). Plan-and-Act shows that a naive, un-tuned planner can halve a fine-tuned executor's success (36.36 → 17.16). Gains come back only when the planner is trained on plans matched to the executor and replans after each step (up to 57.58). Several papers report that once grounding is decent, planning errors dominate.

### Cited Findings
- **WebAgent:** single LLM 10/20/10% success; + planning 50/20/30; + summarization only 0/25/15; full split 65/70/80 (real estate/social/map). About 70% of real-estate failures are planning errors — [WebAgent](https://arxiv.org/abs/2307.12856)
- **SeeAct-V on Multimodal-Mind2Web (avg Ele. Acc):** GPT-4 + HTML Choice 42.3; GPT-4 + SoM 25.6; GPT-4 + UGround 44.8; GPT-4o + UGround 46.8. AndroidControl step accuracy: GPT-4o + UGround 48.4/62.4 vs GPT-4 + text Choice 42.1/55.0. The authors say planning errors dominate failures — [UGround](https://arxiv.org/abs/2410.05243)
- **Plan-and-Act on WebArena-Lite:** base executor alone 9.85 vs with a planner up to 44.24. A fine-tuned executor alone gets 36.36; with a base planner 17.16; with an aligned planner + replanning 48.48; full system with synthetic data + CoT 57.58. Dynamic replanning alone is +14.61 (29.63 → 44.24) — [Plan-and-Act](https://arxiv.org/abs/2503.09572)
- **Paper rationale:** "This separation allows each component to excel at its core task"; "the Planner can reason about high-level strategy without getting bogged down in implementation details" — [Plan-and-Act](https://arxiv.org/abs/2503.09572)
- **Planning inside one model also helps:** On the WebArena dev subset, AgentOccam's branch/prune planning adds +7.4 SR for GPT-4-Turbo (36.8 → 44.2) and +1.6 for Gemini-1.5-Flash. This is not a separate model — [AgentOccam](https://arxiv.org/abs/2410.13825)

### Inferences
- **DOMPilot's design ("any LLM plans, small model grounds each step") matches SeeAct-V and the Plan-and-Act executor role.** The evidence suggests three guardrails:
  1. The planner's step phrasing must look like Mind2Web step instructions; few-shot examples drawn from the training data are the cheap fix.
  2. The planner should see the current page, or DOMPilot's element list, and replan after each step rather than emitting the whole plan blind.
  3. Report planner errors and grounding errors separately in the evaluation, since prior work finds planning dominates.
- In WebAgent the small model was the planner that reads HTML, and the big model was the executor. That is the reverse of DOMPilot's roles. What carries over is "split the job and give each part focused input," not who is big.

### Gaps
- No paper found that pairs an LLM planner with a sub-100M grounding model and measures end-to-end success. The smallest grounders with published planner+grounder results are UGround-V1-2B and the DeBERTa-base ranker inside MindAct-style pipelines.
- Plan-and-Act's text and table disagree on the "planner adds X points" figure (9.85 → 29.63 in the text vs 14.21 for a base planner in the table).
