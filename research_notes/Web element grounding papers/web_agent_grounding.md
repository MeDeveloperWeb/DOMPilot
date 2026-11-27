# Web-agent datasets and element-grounding pipelines (Mind2Web/MindAct, Pasupat 2018, WebLINX DMR, SeeAct, small-model follow-ups)

Scope note: every number below was read from the paper's PDF or HTML text, or from the official repo, unless it is marked "unverified". Mind2Web's Table 2 came out of the PDF with its row labels shifted. I rebuilt it from the paper's own prose ("best model achieves 52.0% step SR Cross-Task, 38.9% / 39.6%") and cross-checked it against the WebGUM paper, which copies the same rows. Both checks agree.

## Q1. What exactly is MindAct's candidate ranker, and what recall@k does it get on each test split?

### Takeaway
MindAct's ranker is a DeBERTa-v3-base cross-encoder (86M params) built on the Sentence-Transformers CrossEncoder. It scores (task + previous actions, element) pairs with a sigmoid and BCE loss, trained on uniformly random negatives (5 per positive in the released code). It reaches Recall@50 of 88.9% / 85.3% / 85.7% on Cross-Task / Cross-Website / Cross-Domain. Its top-1 accuracy as a stand-alone selector is only 26.8 / 21.6 / 24.5 (element accuracy). That stand-alone "classification baseline" is the closest published analogue to DOMPilot.

### Cited Findings

#### Paper card: Mind2Web / MindAct
- Bibliographic: "Mind2Web: Towards a Generalist Agent for the Web", Xiang Deng, Yu Gu, Boyuan Zheng, Shijie Chen, Samuel Stevens, Boshi Wang, Huan Sun, Yu Su (Ohio State). NeurIPS 2023 Datasets and Benchmarks Track, arXiv:2306.06070 (v3, 9 Dec 2023). — [arXiv](https://arxiv.org/abs/2306.06070); [NeurIPS PDF](https://papers.nips.cc/paper_files/paper/2023/file/5950bf290a1570ea401bf98882128160-Paper-Datasets_and_Benchmarks.pdf)
- Problem: it is the first dataset of open-ended tasks on real-world websites. It has 2,350 tasks from 137 websites across 31 domains (5 top-level: Travel, Shopping, Service, Entertainment, Information). Pages average 1,135 elements and tasks average 7.3 actions. Tasks describe a high-level goal, not step-by-step instructions. — [arXiv PDF, §2, Table 1](https://arxiv.org/abs/2306.06070)
- Pipeline: two stages. A "fine-tuned small LM is used to rank the elements present on a webpage, yielding a small pool of promising candidates". An LLM then predicts the action (element + operation + value) from a pruned snippet. — [arXiv PDF, §3](https://arxiv.org/abs/2306.06070)
- Ranker input: "We formulate the task query by concatenating the task description with previous actions." Each element's text is "a combination of the element's tag, its textual content, and salient attribute values, as well as the textual representation of its parent and child elements". The pair is fed "to an encoder-only LM through the cross-encoder architecture". — [arXiv PDF, §3.1](https://arxiv.org/abs/2306.06070)
- Ranker training: "we randomly sample negative elements from the webpage, and use the target element as the positive example. The matching score is passed through a sigmoid activation function and optimized with a binary cross entropy loss. At inference time, we score all elements in the webpage and pick the top-k elements". — [arXiv PDF, §3.1](https://arxiv.org/abs/2306.06070)
- Ranker model: "We use the Cross-Encoder implementation from Sentence-Transformers and use DeBERTa as the backbone model. More specifically, we use DeBERTa-v3-base". The paper describes it as "the base version DeBERTaB with 86M parameters". Hyperparameters: batch 32, 5 epochs, LR 3e-5. — [arXiv PDF, App. C.2, Table 4, §4.3](https://arxiv.org/abs/2306.06070)
- Exact formats in the released code:
  - Query string: `f'task is: {confirmed_task}\nPrevious actions: {"; ".join(previous_actions[-3:])}'`, so only the last 3 previous actions are used.
  - Candidate string: `"ancestors: {ancestor_repr}\ntarget: {subtree_repr}"`. The target subtree is truncated to its first 100 whitespace tokens and the ancestor path to its last 50.
  - Pair order is `texts=[candidate, query]`.
  — [Mind2Web repo, src/candidate_generation/dataloader.py](https://raw.githubusercontent.com/OSU-NLP-Group/Mind2Web/main/src/candidate_generation/dataloader.py)
- Negatives in the released code: `neg_ratio=5` (5 negatives per positive). Positives are drawn with `random.choice(sample["pos_candidates"])` and negatives with `random.choice(sample["neg_candidates"])`, so there is no hard-negative mining. Config: `neg_ratio: 5`, batch 32, LR 3e-5, 5 epochs, AMP. — [dataloader.py](https://raw.githubusercontent.com/OSU-NLP-Group/Mind2Web/main/src/candidate_generation/dataloader.py); [conf/config.yaml](https://raw.githubusercontent.com/OSU-NLP-Group/Mind2Web/main/src/candidate_generation/conf/config.yaml)
- Positives include equivalent elements. A heuristic finds "the nearest clickable element to the ground truth" and adds "all its visible descendants that are located within its post-rendering bounding box". "For both training and evaluation stages, all acceptable elements are considered positive." — [arXiv PDF, App. C.1](https://arxiv.org/abs/2306.06070)
- Page cleaning: "keeping only elements that are visible and carry substantial semantic meaning … reduces the average number of elements from 1,135 to 580, while still maintaining an overall recall of 94.7% for the target element in the training data." — [arXiv PDF, §4.2](https://arxiv.org/abs/2306.06070)
- Recall: "it achieves 88.9% / 85.3% / 85.7% Recall@50 on Test Cross-Task, Test Cross-Website and Test Cross-Domain, respectively. We use its top-50 ranking results as the candidate pool for all subsequent experiments." — [arXiv PDF, §4.3](https://arxiv.org/abs/2306.06070)
- Recall at other k: Dual-VCR (same lab) reports the MindAct ranker ("MindActRank") at Recall@1 25.4, @5 61.0, @10 73.5, @50 88.9. Its own ranker reaches @1 38.4, @5 71.6, @10 79.7, @50 90.1. The table does not name the split. — [Dual-VCR, arXiv:2402.04476, Table 2](https://arxiv.org/html/2402.04476v2)
- Ranker used as the final selector ("Classification" row, DeBERTa-base): Element Acc 26.8 (Cross-Task), 21.6 (Cross-Website), 24.5 (Cross-Domain). No operation is predicted. The paper says this design "cannot predict actions and the element selection performance is also not competitive". — [arXiv PDF, Table 2, §4.3](https://arxiv.org/abs/2306.06070)
- Stage 2, multi-choice QA:
  - The top-k candidates are used to "prune the webpage snapshot and construct snippets that only include the selected candidates and their neighbours".
  - Element selection is turned into multi-choice QA: "up to 5 candidate elements within each input, together with a None option". The LM also generates the operation and value. Training uses a left-to-right LM objective on ground-truth actions.
  - Inference runs as a tournament: "divide the top-k candidates into multiple clusters of five options. If more than one option is selected after a round, we form new groups with the selected ones. This process repeats until a single element is selected, or all options are rejected".
  — [arXiv PDF, §3.2, Fig. 5](https://arxiv.org/abs/2306.06070)
- The prompt format in Fig. 5 is: "Based on the HTML webpage above, try to complete the following task: Task: … Previous actions: … What should be the next action? Please select from the following choices (If the correct action is not in the page above, please select A. 'None of the above')". The answer has the form "C. Action: SELECT Value: Queen". — [arXiv PDF, Fig. 5](https://arxiv.org/abs/2306.06070)
- Grouping is randomised: "we shuffle the elements in the webpage and randomly group them into multi-choice questions". Over 5 seeds the step-SR standard deviation is below 1 (Flan-T5-B 41.5±0.7 / 30.0±0.8 / 31.3±0.5; L 49.9±0.2 / 35.7±0.5 / 36.7±0.3; XL 51.9±0.8 / 39.5±0.2 / 39.6±0.2). — [arXiv PDF, App. D.1, Table 5](https://arxiv.org/abs/2306.06070)
- Compute: Flan-T5-XL and Large were trained on 4×A100 80GB; the other models on a single A6000 48GB. The paper reports no inference latency. — [arXiv PDF, App. C.2](https://arxiv.org/abs/2306.06070)

### Inferences
- MindAct's ranker and DOMPilot have the same architecture type (a cross-encoder over (query, element) pairs). DOMPilot is about 4× smaller (MiniLM-L6, 22.7M, vs DeBERTa-v3-base, 86M). It uses a listwise softmax over 41 candidates, where MindAct uses pointwise BCE with 5 negatives. DOMPilot also has a plain `[i] role "label"` element line, where MindAct uses an ancestors + subtree HTML string.
- Recall@50 is a hard ceiling on MindAct's element accuracy, because a target outside the top 50 can never be picked. DOMPilot should report Recall@1/5/10/50 on the official splits so it can be placed directly against the 25.4 / 61.0 / 73.5 / 88.9 curve.
- Neither MindAct nor WebLINX's DMR uses hard negatives. Hard negatives mined from a first-pass DOMPilot model are a cheap thing to try that the baselines did not.

### Gaps
- The Mind2Web paper reports only Recall@50. Recall@1/5/10 per split come from Dual-VCR's single unlabeled table; the matching 88.9 at @50 suggests it is Cross-Task, but that is not stated.
- The max token length of the ranker (Sentence-Transformers default vs an explicit setting) was not found in dataloader.py or config.yaml.
- No ranker latency appears in the Mind2Web paper. The only figure is WebLINX's measurement of the "M2W-DeBERTa" ranker (916 ms per turn on WebLINX pages, see Q4).

## Q2. What are the official Mind2Web metrics, and how is step success defined?

### Takeaway
Mind2Web reports four metrics: Element Accuracy, Operation F1, Step Success Rate and (whole-task) Success Rate. Every step is scored independently with the ground-truth action history given. A step succeeds only if the element is one of the "acceptable" elements and the operation (with its value) is correct. Step metrics are macro-averaged over tasks, not over steps.

### Cited Findings
- Element Accuracy "compares the selected element with all acceptable elements". — [arXiv PDF, §4.2](https://arxiv.org/abs/2306.06070)
- Operation F1 "calculates token-level F1 score for the predicted operation. This is the same as accuracy for Click, but considers the correctness of the input value for Type and Select Option." — [arXiv PDF, §4.2](https://arxiv.org/abs/2306.06070)
- "Each step of the task is evaluated independently with the ground truth action history provided." — [arXiv PDF, §4.2](https://arxiv.org/abs/2306.06070)
- Step SR: "A step is regarded as successful only if both the selected element and the predicted operation are correct." Task SR: "A task is regarded successful only if all steps have succeeded. It is therefore a stringent metric." — [arXiv PDF, §4.2](https://arxiv.org/abs/2306.06070)
- Averaging: "For step-wise metrics, we report macro average across tasks." — [arXiv PDF, §4.2 and Table 2 caption](https://arxiv.org/abs/2306.06070)
- Operations are CLICK, TYPE and SELECT (Fig. 2 shows CLICK, TYPE: 10002, SELECT: Pickup). The Fig. 5 output is "Action: SELECT Value: Queen". — [arXiv PDF, Fig. 2, Fig. 5](https://arxiv.org/abs/2306.06070)
- Test splits:

  | Split | What is held out | Tasks | Websites |
  |---|---|---|---|
  | Cross-Domain | Top-level domains Information and Service | 912 | 73 |
  | Cross-Website | 10 websites from each remaining top-level domain | 177 | not stated |
  | Cross-Task | Random 20% of the remaining data | 252 | 69 |
  | Train | Everything else | 1,009 | 73 |

  — [arXiv PDF, §4.1](https://arxiv.org/abs/2306.06070)
- Split behaviour: "All models perform best on the Cross-Task setting, with over 10% absolute gap (step SR) on average compared with Cross-Website and Cross-Domain". Cross-Website and Cross-Domain are "notably similar". — [arXiv PDF, §4.3](https://arxiv.org/abs/2306.06070)
- Known evaluation caveat: actions are evaluated against cached snapshots, "potentially leading to false negatives due to the existence of multiple" valid ways to do a task. SeeAct shows that online task SR can be much higher than offline task SR because "multiple valid plans" exist. — [arXiv PDF, Limitations](https://arxiv.org/abs/2306.06070); [SeeAct, arXiv:2401.01614](https://arxiv.org/html/2401.01614)

### Inferences
- To be "MindAct-style", DOMPilot's evaluator needs four things:
  1. Use all acceptable elements as positives.
  2. Feed ground-truth previous actions.
  3. Macro-average Ele Acc, Op F1 and Step SR per task, then over tasks.
  4. Score a step as failed when the target is not among the candidates DOMPilot ranks.

  A micro average over steps will give different numbers from the published ones.
- Op F1 is token-level, so DOMPilot's value-span head gets partial credit in Op F1 but needs an exactly correct operation for Step SR. Report Op F1 separately so the value head's contribution is visible.

### Gaps
- I did not check in the repo's metric code whether "operation correct" for Step SR means Op F1 = 1.0 (exact value match) or something looser. The paper only says "predicted operation are correct". Check `src/action_prediction/metric.py` before the final evaluation.

## Q3. What are the best published numbers on Mind2Web test splits for small (<1B) models, and for large ones?

### Takeaway
On the original text-only Mind2Web test splits, the best verified sub-1B results are MindAct with Flan-T5-Large (Step SR 50.3 / 35.3 / 37.3, using the 86M DeBERTa ranker) and WebGUM-Large (51.9 / 39.3 / 40.2; its size is not verified as under 1B). With Flan-T5-base, MindAct gets 41.0 / 29.5 / 31.6. 3B models reach about 52–54 Step SR on Cross-Task (MindAct-XL, WebGUM-XL). On the screenshot-based Multimodal-Mind2Web variant, recent 7B VLM agents reach about 53–57 Step SR. Task SR stays below 10% for every offline model listed here.

### Cited Findings

#### Mind2Web Table 2: all MindAct variants (Ele Acc / Op F1 / Step SR / Task SR)
| Model | Cross-Task | Cross-Website | Cross-Domain |
|---|---|---|---|
| Classification (DeBERTa-base, 86M; element only) | 26.8 / – / – / – | 21.6 / – / – / – | 24.5 / – / – / – |
| Generation (Flan-T5-base, 220M, generates element) | 20.2 / 52.0 / 17.5 / 0.0 | 13.9 / 44.7 / 11.0 / 0.0 | 14.2 / 44.7 / 11.9 / 0.4 |
| MindAct w/ Flan-T5-B | 43.6 / 76.8 / 41.0 / 4.0 | 32.1 / 67.6 / 29.5 / 1.7 | 33.9 / 67.3 / 31.6 / 1.6 |
| MindAct w/ Flan-T5-L | 53.4 / 75.7 / 50.3 / 7.1 | 39.2 / 67.1 / 35.3 / 1.1 | 39.7 / 67.2 / 37.3 / 2.7 |
| MindAct w/ Flan-T5-XL | 55.1 / 75.7 / 52.0 / 5.2 | 42.0 / 65.2 / 38.9 / 5.1 | 42.1 / 66.5 / 39.6 / 2.9 |
| MindAct w/ GPT-3.5 (3-shot) | 20.3 / 56.6 / 17.4 / 0.8 | 19.3 / 48.8 / 16.2 / 0.6 | 21.6 / 52.8 / 18.6 / 1.0 |
| MindAct w/ GPT-4 (3-shot, 50 tasks, top-10 cands) | 41.6 / 60.6 / 36.2 / 2.0 | 35.8 / 51.1 / 30.1 / 2.0 | 37.1 / 46.5 / 26.4 / 2.0 |

Source for the table: [Mind2Web arXiv PDF, Table 2](https://arxiv.org/abs/2306.06070). The Flan-T5-L and XL rows match the copy in [WebGUM, ICLR 2024](https://object.cloud.sdsc.edu/v1/AUTH_da4962d3368042ac8337e2dfdd3e7bf3/ml-papers-txt/ICLR/2024/multimodal_web_navigation_with_instructionfinetuned_foundation_models__bdbd8445.txt).

- Flan-T5-base is stated as "220M". The paper text does not give the Large and XL sizes; ~780M and ~3B are the public model-card sizes (unverified here). — [arXiv PDF, §4.3](https://arxiv.org/abs/2306.06070)
- Zero-shot Flan-T5-XL gets only 10.8 / 7.8 / 11.7 step SR, against 52.0 / 38.9 / 39.6 after fine-tuning. — [arXiv PDF, App. D.2, Table 6](https://arxiv.org/abs/2306.06070)
- On the 50-task GPT-4 subsets, step SR (full test set in brackets) is:
  - Flan-T5-B: 43.3 (41.0) / 25.3 (29.5) / 28.1 (31.6)
  - Flan-T5-L: 48.1 (50.3) / 30.8 (35.3) / 27.6 (37.3)
  - Flan-T5-XL: 47.9 (52.0) / 33.3 (38.9) / 34.6 (39.6)
  - GPT-3.5: 15.2 (17.4) / 15.1 (16.2) / 16.7 (18.6)
  - GPT-4: 36.2 / 30.1 / 26.4

  — [arXiv PDF, App. D.3, Table 7](https://arxiv.org/abs/2306.06070)

#### Small-model follow-ups (<1B or near it), original Mind2Web splits
- Dual-VCR. "Dual-View Visual Contextualization for Web Navigation", Jihyung Kil, Chan Hee Song, Boyuan Zheng, Xiang Deng, Yu Su, Wei-Lun Chao (Ohio State), CVPR 2024, arXiv:2402.04476.
  - Method: it keeps MindAct's DeBERTa-base ranker and Flan-T5-base predictor. Each element gets its M=5 visual neighbours (nearest bounding-box centres on the screenshot) and Pix2Struct ViT ROI features. The neighbours' HTML text is appended to each candidate.
  - Results (Ele Acc / Op F1 / Step SR):

    | Model | Cross-Task | Cross-Website | Cross-Domain |
    |---|---|---|---|
    | Reproduced MindAct baseline | 42.0 / 74.9 / 41.1 | 30.7 / 67.0 / 30.0 | 31.5 / 66.6 / 31.0 |
    | Dual-VCR, text neighbours only | 45.3 / 78.4 / 44.5 | 32.0 / 71.5 / 31.5 | 32.4 / 72.9 / 32.0 |
    | Dual-VCR, text + visual | 47.0 / 78.7 / 46.0 | 32.7 / 72.0 / 32.5 | 33.2 / 73.3 / 32.5 |

  - Ranker Recall@1 rises from 25.4 to 37.3 with neighbour text alone, and to 38.4 with visual features added.

  — [arXiv:2402.04476 v2](https://arxiv.org/html/2402.04476v2); [CVPR 2024 supplemental](https://openaccess.thecvf.com/content/CVPR2024/supplemental/Kil_Dual-View_Visual_Contextualization_CVPR_2024_supplemental.pdf)
- WebGUM. "Multimodal Web Navigation with Instruction-Finetuned Foundation Models", Hiroki Furuta, Kuang-Huei Lee, Ofir Nachum, Yutaka Matsuo, Aleksandra Faust, Shixiang Shane Gu, Izzeddin Gur, ICLR 2024, arXiv:2305.11854.
  - Method: pre-trained on 401K MiniWoB++ episodes, then fine-tuned on the Mind2Web train set. Input is the MindAct top-50 candidates, the instruction and the history; output is element id, operation and value.
  - Results (Ele Acc / Op F1 / Step SR / Task SR):

    | Model | Cross-Task | Cross-Website | Cross-Domain |
    |---|---|---|---|
    | WebGUM-Large | 55.3 / 78.9 / 51.9 / 7.5 | 43.6 / 70.3 / 39.3 / 5.1 | 42.8 / 70.6 / 40.2 / 2.9 |
    | WebGUM-XL | 57.2 / 80.3 / 53.7 / 8.5 | 45.3 / 70.9 / 41.6 / 5.2 | 43.9 / 72.2 / 41.4 / 3.2 |

  — [WebGUM ICLR 2024 text](https://object.cloud.sdsc.edu/v1/AUTH_da4962d3368042ac8337e2dfdd3e7bf3/ml-papers-txt/ICLR/2024/multimodal_web_navigation_with_instructionfinetuned_foundation_models__bdbd8445.txt)
  - Unverified: WebGUM-Large is Flan-T5-Large plus a ViT encoder, so it is probably just under or around 1B parameters. The fetched text does not give the parameter count.
- GoClick. "GoClick: Lightweight Element Grounding Model for Autonomous GUI Interaction", Hongxin Li, Yuntao Chen, Zhaoxiang Zhang, arXiv:2604.23941 (Apr 2026).
  - A 230M-parameter screenshot-based (Florence-2-derived) grounding model. The submitter says it was evaluated on Mind2Web among other benchmarks and claims "high inference speed" for phones.
  - The HF model cards list Base at 0.3B and Large at 0.8B, which conflicts with the 230M figure. No Mind2Web numbers or latency figures were visible.

  — [HF Papers page](https://huggingface.co/papers/2604.23941)

#### Large-model context
- SeeAct. "GPT-4V(ision) is a Generalist Web Agent, if Grounded", Boyuan Zheng, Boyu Gou, Jihyung Kil, Huan Sun, Yu Su. ICML 2024 (PMLR 235:61349–61385), arXiv:2401.01614.
  - It evaluates on Multimodal-Mind2Web (Mind2Web test tasks with aligned screenshots).
  - Results (Ele Acc / Op F1 / Step SR):

    | Model | Cross-Task | Cross-Website | Cross-Domain |
    |---|---|---|---|
    | FLAN-T5-XL (SFT) | 57.1 / 75.7 / 53.5 | 43.8 / 67.7 / 41.1 | 41.4 / 65.9 / 38.9 |
    | SeeAct GPT-4V | 46.4 / 73.4 / 40.2 | 38.0 / 67.8 / 32.4 | 42.4 / 69.3 / 36.8 |
    | GPT-4V with oracle grounding (30-task subsets) | 66.4 / 79.2 / 61.9 | 69.5 / 78.9 / 65.0 | 72.8 / 73.6 / 62.1 |

  — [arXiv HTML v2, Table 2](https://arxiv.org/html/2401.01614); [PMLR](https://proceedings.mlr.press/v235/zheng24e.html)
  - Discrepancy: SeeAct's FLAN-T5-XL row (57.1 / 53.5 Cross-Task) differs from the Mind2Web paper (55.1 / 52.0). This is probably a re-evaluation on the multimodal subset, but that is unverified.
- Synapse. "Synapse: Trajectory-as-Exemplar Prompting with Memory for Computer Control", Longtao Zheng, Rundong Wang, Xinrun Wang, Bo An, ICLR 2024, arXiv:2306.07863.
  - LLM: gpt-3.5-turbo-16k-0613.
  - Candidates: it uses the same MindAct ranker but keeps only the top-3 elements for the previous observation and the top-5 for the current one. This drops recall from 86% to 53%, yet step SR goes up.
  - Results for the full system (Ele Acc / Step SR / Task SR):

    | Model | Cross-Task | Cross-Website | Cross-Domain |
    |---|---|---|---|
    | Synapse, GPT-3.5 | 34.0 / 30.6 / 2.4 | 29.1 / 24.2 / 0.6 | 29.6 / 26.4 / 1.5 |
    | MindAct, CodeLlama-7B (for scale) | 11.2 / 7.7 / 0.4 | 12.4 / 9.0 / 0.6 | 13.8 / 9.9 / 0.2 |

  — [arXiv HTML v3](https://arxiv.org/html/2306.07863v3)
- Explorer. "Explorer: Scaling Exploration-driven Web Trajectory Synthesis for Multimodal Web Agents", Pahuja, Lu, Rosset, Gou, Mitra, Whitehead, Su, Awadallah, arXiv:2502.11357 (also listed at ACL Findings 2025).
  - Multimodal-Mind2Web Step SR (Ele Acc / Op F1 / Step SR):

    | Model | Cross-Task | Cross-Website | Cross-Domain | Avg Step SR |
    |---|---|---|---|---|
    | Explorer-7B (Syn + M2W) | 56.5 / 90.3 / 53.2 | 60.5 / 90.7 / 56.7 | 55.7 / 90.4 / 53.0 | 54.3 |
    | AgentTrek-7B | 60.8 / 88.9 / 55.7 | 57.6 / 88.1 / 51.4 | 56.0 / 87.5 / 52.6 | 53.2 |
    | Explorer-4B (Syn + M2W) | 53.4 / 88.1 / 50.7 | 55.6 / 89.5 / 51.4 | 49.8 / 88.8 / 47.2 | 49.8 |
    | MiniCPM-3.1B | 23.8 / 86.8 / 20.8 | 20.3 / 81.7 / 17.3 | 17.9 / 74.5 / 14.6 | 17.6 |
    | SeeClick-9.6B | 26.3 / 86.2 / 23.7 | 21.9 / 82.9 / 18.8 | 22.1 / 84.1 / 20.2 | 20.9 |

  — [arXiv:2502.11357, Table 6](https://arxiv.org/abs/2502.11357); [ACL Anthology listing](https://aclanthology.org/2025.findings-acl.326.pdf)
  - Note: I rebuilt the Explorer rows from a garbled PDF extraction. Each row's three step-SR values average to the printed "Avg." column, which confirms the alignment.
- A secondary leaderboard (wizwand) lists UI-TARS-7B at 63.1 and UI-TARS-7B with a GPT-4.1 planner at 66 Step SR on Multimodal-Mind2Web. This is a secondary source and was not checked against the primary paper. — [wizwand](https://www.wizwand.com/sota/step-execution-on-multimodal-mind2web)

### Inferences
- The closest fair bars for DOMPilot are:
  - (a) the DeBERTa "Classification" row (single small cross-encoder, element only: 26.8 / 21.6 / 24.5 Ele Acc);
  - (b) MindAct with Flan-T5-base (DeBERTa 86M + Flan-T5 220M ≈ 306M total: 41.0 / 29.5 / 31.6 Step SR).

  Matching or beating (a) on Ele Acc with a 22.7M model is a realistic, defensible claim. Reaching (b) on Step SR would be a strong result for a single-stage 22.7M model.
- Multimodal-Mind2Web numbers (SeeAct, Explorer, AgentTrek) use screenshots and a partly different evaluation set. Cite them as context only, not as directly comparable to text-only MindAct numbers.

### Gaps
- I found no published paper that fine-tunes a sub-100M encoder end-to-end (element + op + value, without a second-stage generator) on Mind2Web and reports official test-split numbers. This looks like an open niche for DOMPilot, but my search was not exhaustive.
- WebGUM-Large's exact parameter count was not verified.
- GoClick's Mind2Web numbers and any latency figures were not retrieved; the full paper was not read.
- "From Grounding to Planning: Benchmarking Bottlenecks in Web Agents" (Shlomov et al., arXiv:2409.01927, ECAI 2025) claims "grounding is not a significant bottleneck" on Mind2Web, but I only read the abstract, not its numbers. — [arXiv abs](https://arxiv.org/abs/2409.01927)

## Q4. How does DOMPilot's design (single small cross-encoder + op/value heads, no second-stage LLM) differ from these pipelines? Includes per-paper notes on Pasupat 2018, WebLINX and SeeAct.

### Takeaway
Every published Mind2Web pipeline is two-stage: a small ranker narrows the page to top-k candidates, then a 220M–3B+ generator picks the element and writes the operation and value. DOMPilot collapses this into one 22.7M MiniLM cross-encoder with classification and span heads, which is closest to MindAct's "classification baseline" plus heads. WebLINX shows that a MiniLM-sized ranker gets close to the DeBERTa cross-encoder's recall at about 5× lower latency. Pasupat 2018 is the closest precedent for DOMPilot's atomic step-command mode.

### Cited Findings

#### Paper card: Pasupat et al. 2018 (step-command grounding)
- Bibliographic: "Mapping natural language commands to web elements", Panupong Pasupat, Tian-Shun Jiang, Evan Zheran Liu, Kelvin Guu, Percy Liang (Stanford). EMNLP 2018, pp. 4970–4976, ACL Anthology D18-1540, arXiv:1808.09132. Code: stanfordnlp/phrasenode. — [ACL Anthology](https://aclanthology.org/D18-1540/); [arXiv](https://arxiv.org/abs/1808.09132)
- Task: "Given a web page w with elements e1, …, ek and a command c, the task is to select the element e". It is single-step, with no history and no operation. — [arXiv PDF, §2](https://arxiv.org/abs/1808.09132)
- Data:
  - 51,663 commands on 1,835 web pages (archived home pages of the top 10,000 websites).
  - Workers referenced exactly one element from "visible links, inputs, and buttons" and got a bonus for not copying the element's exact wording.
  - Split 70/10/20 with no page overlap.
  - Pages average 1,051 elements; commands average 4.1 tokens.
  - "commands have word overlap with 5.9 leaf elements on the page".

  — [arXiv PDF, §2.1–2.2](https://arxiv.org/abs/1808.09132)
- Models:
  - (1) TF-IDF retrieval over the element's text and tokenized attributes (id, class, placeholder, label, tooltip, aria, name, src, href), with attribute tokens down-weighted.
  - (2) An embedding model with GloVe-averaged command embedding f(c). The element embedding g(e) uses text content (first 10 tokens), text attributes, string attributes (tag/id/class) and visual features (centre x, y as page fractions, plus a visibility flag). It scores with a linear layer over [f; g; f⊙g] and a softmax over all page elements (max log-likelihood). Optional spatial context embeds the top/bottom/left/right neighbours.
  - (3) An alignment model: a token-by-token dot-product matrix → 2 conv layers (3×3) → 2×2 max-pool → tag embedding → linear.

  — [arXiv PDF, §3](https://arxiv.org/abs/1808.09132)
- Results (accuracy %, Table 2):

  | Model | Full | No texts | No attributes | No spatial context |
  |---|---|---|---|---|
  | Retrieval | 36.55 | – | – | – |
  | Embedding | 56.05 | 23.62 | 55.43 | 58.87 |
  | Alignment | 50.74 | 15.94 | 48.51 | 50.66 |

  "text contents are the most important input signal", attributes "also play an important role", and spatial context gives only a "very small" gain for alignment. — [arXiv PDF, Table 2, §4.1](https://arxiv.org/abs/1808.09132)
  - Caveat: I rebuilt the row-to-number mapping from a garbled PDF extraction. It is consistent with the text (spatial context helps alignment slightly and does not help embedding), but check it against the PDF.
- Error analysis (embedding / alignment, 100 dev errors):

  | Error type | Embedding | Alignment |
  |---|---|---|
  | Fail to match strings | 26.8% | 11.6% |
  | Fail to perform reasoning | 15.9% | 13.7% |
  | Select a less prominent element | 19.8% | 24.8% |

  The most frequent reasoning failure is a text box referenced by its nearby label. — [arXiv PDF, Table 3, §4.2](https://arxiv.org/abs/1808.09132)

#### Paper card: WebLINX and its Dense Markup Ranker (DMR)
- Bibliographic: "WebLINX: Real-World Website Navigation with Multi-Turn Dialogue", Xing Han Lù, Zdeněk Kasner, Siva Reddy. ICML 2024 (PMLR 235:33007–33056), arXiv:2402.05930. — [PMLR](https://proceedings.mlr.press/v235/lu24e.html); [arXiv HTML](https://arxiv.org/html/2402.05930)
- Data:
  - 2,337 demonstrations with over 100K actions and utterances, averaging 43 turns each.
  - 155 real-world websites in 8 categories and 50 subcategories.
  - Splits: Train, Valid, Test_iid, and the OOD splits Test_web, Test_cat, Test_geo and Test_vis.
  - Metrics: Intent Match; element IoU (bounding box) for click, textinput and submit; chrF / URLF text F1; an overall micro-averaged turn score.

  — [arXiv HTML](https://arxiv.org/html/2402.05930)
- DMR architecture: a bi-encoder (dual encoder). The state and each candidate are encoded separately and scored by cosine similarity. The authors tried all-MiniLM-L6-v2, bge-small-en-v1.5 and gte-base and chose fine-tuned MiniLM.
  - Candidates are represented as text with tag, XPath, bounding box, attributes and child tags.
  - The loss is a cosine-similarity regression (MSE) with label 1 for the target and 0 otherwise. No hard-negative mining is described.
  - It keeps the top-10 candidates.

  — [arXiv HTML, App. B.4](https://arxiv.org/html/2402.05930)
- DMR vs MindAct's ranker, Recall@10 on WebLINX (Table 13):

  | Ranker | ID | Test_vis | Test_geo | Test_cat | Test_web | Test_ood |
  |---|---|---|---|---|---|---|
  | MiniLM (DMR) | 74.27 | 59.73 | 50.95 | 44.05 | 52.75 | 51.87 |
  | DeBERTa (MindAct cross-encoder) | 76.86 | 63.28 | 52.76 | 48.43 | 54.65 | 54.78 |

  MiniLM "is close to the DeBERTa cross-encoder from MindAct" while being "substantially more computationally efficient". — [arXiv HTML, Table 13](https://arxiv.org/html/2402.05930)
- Latency (the only ranker latency figures found in this literature):
  - Over 24,418 active turns, M2W-DeBERTa "needed on average 916 ms" per turn to select candidates, against 186 ms for DMR-MiniLM.
  - On the full training set: 22,385 s against 4,545 s.
  - Hardware listed: AMD EPYC 7453 CPU and RTX A6000 GPU. It is not clear whether ranking ran on CPU or GPU.
  - The paper sums this up as "5 times faster … at the cost of slightly lower recall".

  — [arXiv HTML, §5 and App. B.4](https://arxiv.org/html/2402.05930)
- Downstream (Test_ood overall score):

  | Model | Overall (Test_ood) |
  |---|---|
  | Sheared-LLaMA 2.7B (fine-tuned) | 25.0 |
  | Flan-T5 3B (fine-tuned) | 23.8 |
  | MindAct 3B | 20.9 |
  | GPT-4T (zero-shot) | 10.7 |

  — [arXiv HTML, Table 4](https://arxiv.org/html/2402.05930)

#### Paper card: SeeAct (grounding as the bottleneck)
- Problem: given a correct textual action plan from GPT-4V, map it to the right element. The paper compares three grounding strategies: Element Attributes (heuristic DOM search), Textual Choices (MindAct-style multi-choice with "none"), and Image Annotation (set-of-mark labels on the screenshot).
  - It uses MindAct's DeBERTa-base cross-encoder to keep the top-50 candidates.
  - For Choices and Annotation, these are grouped 17 per group; MindAct baselines use groups of 5.

  — [arXiv HTML v2](https://arxiv.org/html/2401.01614)
- GPT-4V step SR by grounding strategy (30-task subsets, Cross-Task / Cross-Website / Cross-Domain):

  | Strategy | Cross-Task | Cross-Website | Cross-Domain |
  |---|---|---|---|
  | Attributes | 16.1 | 12.1 | 19.0 |
  | Annotation | 20.3 | 13.9 | 23.7 |
  | Choices | 39.1 | 32.7 | 42.0 |
  | Oracle | 61.9 | 65.0 | 62.1 |

  "Grounding still remains a major challenge." About 54% of annotation errors are hallucinated boxes or labels. — [arXiv HTML v2, Table 3](https://arxiv.org/html/2401.01614)
- Online whole-task SR on 90 live tasks: FLAN-T5-XL 8.9%, GPT-4 13.3%, SeeAct-Choice 37.8%, SeeAct-Oracle 51.1%. — [arXiv HTML v2](https://arxiv.org/html/2401.01614)

#### Other latency note
- The "Turbocharging Web Automation" paper (Zhu, Tang, Liao, Appalaraju, arXiv:2507.21369, 2025) compresses history on Mind2Web and WebLINX. It reports "1.2–5.4% absolute accuracy improvements", and a search snippet says the compressor adds 79% latency. Its model sizes and splits were not verified. — [arXiv abs](https://arxiv.org/abs/2507.21369)

### Inferences
- Architectural difference: MindAct, WebGUM, Dual-VCR, SeeAct and Synapse all use a ranker plus a large generator (220M–3B fine-tuned, or GPT-class), with multi-choice tournaments over groups of 5 or 17. DOMPilot uses a single 22.7M cross-encoder with a softmax over candidates, an op classifier, and a span-copy value head. It is roughly 13× smaller than MindAct-base's total (~306M) and needs one forward pass per candidate and no autoregressive decoding.
- The trade-off: MindAct's own Table 2 shows the encoder-only "classification" approach was weaker than multi-choice QA at selecting elements (26.8 vs 43.6 Cross-Task). DOMPilot should expect its full-goal Ele Acc on official splits to land closer to the classification row than to MindAct-L.
- DOMPilot's internal full-goal result (0.48) is measured against 40 random negatives. The official setting is much harder: about 580 cleaned elements per page, or MindAct's top-50 candidates, which are hard negatives by construction. A drop is likely, so report both settings honestly.
- What to borrow:
  1. MindAct's exact evaluation protocol: acceptable elements, macro-averaging, Recall@50 reporting, and the top-50 candidate files from the official ranker for a like-for-like comparison.
  2. Richer element lines. Pasupat's ablation shows text dominates but attributes help. Dual-VCR shows that adding neighbour text raises Recall@1 from 25.4 to 37.3. Adding the parent or nearby label text to `[i] role "label"` would target the "text box referenced by nearby label" failure Pasupat identifies.
  3. Hard negatives, which neither MindAct (random, 5:1) nor DMR (MSE, no mining) used.
  4. WebLINX's latency framing (916 ms DeBERTa vs 186 ms MiniLM) to position DOMPilot's 100–400 ms CPU figure.
- Pasupat's dataset (single atomic commands, whole-page selection, 56.05% best accuracy) could serve as an external sanity benchmark for DOMPilot's step-command mode. DOMPilot's 0.93 comes from 41-candidate scoring on Mind2Web-derived steps, so it is not comparable to Pasupat's whole-page numbers.

### Gaps
- No paper found reports CPU latency for a Mind2Web element selector. WebLINX's 916 / 186 ms figures are on WebLINX pages, and it is unclear whether they were measured on CPU or GPU.
- I could not verify the exact DMR query template or which MiniLM checkpoint was fine-tuned, beyond "all-MiniLM-L6-v2" being among those tried.
- Whether Pasupat's Table 2 numbers are test-set or dev-set accuracy is not explicit in the extracted text; it is presumably test.
