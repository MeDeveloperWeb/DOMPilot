# DOMPilot extends MindAct's ranker into untested territory

DOMPilot's closest published relative is the candidate ranker inside MindAct, the baseline system of the Mind2Web paper. That ranker is a **DeBERTa-v3-base cross-encoder (86M parameters)** that scores (task + previous actions, element) pairs the same way DOMPilot does. Used on its own as the final picker, it chooses the right element only **26.8 / 21.6 / 24.5%** of the time on the Cross-Task / Cross-Website / Cross-Domain test splits ([Deng et al. 2023](https://arxiv.org/abs/2306.06070)). Three other papers each share one core part of DOMPilot's design. Pasupat et al. mapped short natural-language commands to one element on a web page ([Pasupat et al. 2018](https://arxiv.org/abs/1808.09132)). WebLINX showed that a MiniLM-sized ranker runs about **5x faster** than MindAct's DeBERTa ranker and loses only a little recall ([Lù et al. 2024](https://arxiv.org/html/2402.05930)). UGround's SeeAct-V uses DOMPilot's split exactly: a large planner writes the step and a small model finds the element ([Gou et al. 2025](https://arxiv.org/abs/2410.05243)). The research found **no paper that fine-tunes a sub-100M encoder to output element, operation and value in one pass and reports official Mind2Web test-split numbers**. It also found none that studies calibrated deferral from a small DOM encoder to an LLM planner. So DOMPilot fills a real gap, but no published baseline exists at its size, and the search was broad rather than exhaustive. DOMPilot's current goal-mode element accuracy of 0.548 was measured against 40 random negatives ([PROGRESS.md](../PROGRESS.md)). The official splits score each step against a page of about 580 cleaned elements, so expect a sharp drop. Matching the 26.8 lone-ranker row with a model a quarter the size is a defensible result. MindAct with Flan-T5-base, at **41.0 / 29.5 / 31.6 step success**, is a stretch goal. The four most useful things to borrow are:

1. hard negatives with false-negative filtering (DPR, ANCE, RocketQA);
2. the text of about five neighbouring elements in each element line (Dual-VCR raised top-1 recall from **25.4 to 37.3**);
3. MindAct's exact evaluation protocol, which averages per task first;
4. temperature scaling plus a risk-coverage threshold, both fitted on websites the model never saw (Guo et al.; Geifman and El-Yaniv; SafeGround).

## MindAct's 86M ranker is DOMPilot without the two extra heads

Two terms carry the whole comparison:

- A **cross-encoder** reads the instruction and one element together as a single input and outputs one relevance score. It is accurate but has to run once per element.
- A **bi-encoder** turns the instruction and every element into separate vectors and compares them with cosine similarity, so element vectors can be computed once and reused.

Sentence-BERT measured the trade-off. Finding the most similar pair among 10,000 sentences takes about **65 hours with a BERT cross-encoder and about 5 seconds with a bi-encoder**. The cross-encoder is still about 3 points better on the STS benchmark and 6–7 points better on topics it never saw in training ([Reimers and Gurevych 2019](https://arxiv.org/abs/1908.10084)). DOMPilot is a cross-encoder: `cross-encoder/ms-marco-MiniLM-L6-v2`, with 22.7M parameters, originally trained to score (query, passage) pairs on the MS MARCO passage-ranking dataset ([model card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2)). DOMPilot adds an operation head and a value-span head on top of it ([HANDOFF.md](../HANDOFF.md)).

Mind2Web, the dataset DOMPilot trains on, contains **2,350 open-ended tasks on 137 real websites across 31 domains**. Its pages average 1,135 elements and its tasks average 7.3 actions ([Deng et al. 2023](https://arxiv.org/abs/2306.06070)). The paper's baseline, MindAct, works in two stages:

1. A small ranker scores every element and keeps the top 50.
2. A Flan-T5 model sees those candidates in groups of five plus a "None of the above" option. It writes the chosen element with its operation and value, and repeats this tournament until one element survives.

The stage-one ranker is the part that looks like DOMPilot:

- **Model:** a **DeBERTa-v3-base cross-encoder** built on the Sentence-Transformers CrossEncoder class.
- **Query:** the task text plus the **last three previous actions**.
- **Element text:** an `ancestors: … target: …` string holding the element's tag, text and main attributes plus its parent and child elements. The subtree is cut to 100 tokens and the ancestor path to 50 ([Mind2Web code](https://raw.githubusercontent.com/OSU-NLP-Group/Mind2Web/main/src/candidate_generation/dataloader.py)).
- **Training:** pointwise, meaning every (query, element) pair gets its own sigmoid score and binary cross-entropy loss. It uses **five uniformly random negatives per positive**, batch size 32, learning rate 3e-5 and 5 epochs ([Mind2Web config](https://raw.githubusercontent.com/OSU-NLP-Group/Mind2Web/main/src/candidate_generation/conf/config.yaml)).
- **Positives:** a heuristic marks the nearest clickable element and its visible descendants inside its on-screen box as acceptable answers. All of them count as positives in both training and evaluation.
- **Recall:** the ranker keeps a correct element in its top 50 for **88.9 / 85.3 / 85.7%** of steps on Cross-Task / Cross-Website / Cross-Domain ([Deng et al. 2023](https://arxiv.org/abs/2306.06070)).

The paper also tried this ranker as the final decision-maker, taking its top-1 element directly. That "classification" row scored **26.8 / 21.6 / 24.5% element accuracy** and predicted no operation. The authors concluded it "cannot predict actions and the element selection performance is also not competitive", since the two-stage version with Flan-T5-base reached 43.6% Cross-Task element accuracy ([Deng et al. 2023](https://arxiv.org/abs/2306.06070)). For DOMPilot, that row is the most important number in this literature. It is the only published result for a lone cross-encoder choosing the element on Mind2Web's official splits. DOMPilot is the same design with three changes: it is about 3.8 times smaller, it uses a listwise loss instead of a pointwise one, and it has two heads MindAct's ranker never had. The table below compares DOMPilot with the three systems that share most of its design.

| | MindAct ranker | WebLINX DMR | Pasupat et al. embedding model | DOMPilot (run 2) |
|---|---|---|---|---|
| Paper | Deng et al., NeurIPS 2023 | Lù et al., ICML 2024 | Pasupat et al., EMNLP 2018 | this project |
| Model type | Cross-encoder | Bi-encoder | Separate command and element embeddings, linear scorer | Cross-encoder |
| Backbone, size | DeBERTa-v3-base, 86M | Fine-tuned MiniLM (exact checkpoint unconfirmed) | Word-vector (GloVe) based, small | MiniLM-L6, 22.7M |
| Query | Task + last 3 actions | Dialogue state | One short command (4.1 tokens on average) | Task goal or step command + last 4 actions |
| Element text | Ancestors + subtree HTML | Tag, XPath, bounding box, attributes, child tags | Text, attributes, screen position | `[i] role "label"` |
| Training signal | Pointwise BCE, 5 random negatives | Cosine regression, no negative mining | Softmax over all page elements | Listwise softmax, 1 target + 40 random same-page negatives |
| Outputs | Score only | Score only (keeps top 10) | Element | Element, operation, value span, confidence |
| Headline result | Top-50 recall 88.9 / 85.3 / 85.7; top-1 accuracy 26.8 / 21.6 / 24.5 | Top-10 recall 74.27 vs 76.86 for DeBERTa; 186 vs 916 ms per turn | 56.05% accuracy over whole pages | Own validation, 41 candidates: goal mode 0.548 element / 0.479 step success; step-command mode 0.933 / 0.931 |

Sources: [Deng et al. 2023](https://arxiv.org/abs/2306.06070); [Lù et al. 2024](https://arxiv.org/html/2402.05930); [Pasupat et al. 2018](https://arxiv.org/abs/1808.09132); [PROGRESS.md](../PROGRESS.md).

Pasupat et al. is the oldest close relative and the precedent for DOMPilot's step-command mode. Crowd workers wrote **51,663 short commands**. Each one pointed at a single visible link, input or button on one of 1,835 archived home pages averaging 1,051 elements. The model had to pick that element with no history and no operation ([Pasupat et al. 2018](https://arxiv.org/abs/1808.09132)). Their best model embeds the command and each element and takes a softmax over the whole page, the same listwise idea DOMPilot uses. It reached **56.05% accuracy**, against 36.55% for TF-IDF keyword retrieval. Removing element text dropped accuracy to 23.62%, while removing attributes cost less than a point. The most frequent reasoning failure was a text box that the command named by its nearby label. The notes rebuilt that ablation table from a garbled PDF extraction, so check the numbers against the PDF before quoting them.

WebLINX has the only ranker latency comparison in this literature. Its Dense Markup Ranker is a fine-tuned MiniLM **bi-encoder**, trained with a cosine-similarity regression loss and no hard-negative mining. On in-distribution test data, it kept the target in its top 10 for **74.27%** of turns against 76.86% for MindAct's DeBERTa cross-encoder. It took **186 ms instead of 916 ms per turn** ([Lù et al. 2024](https://arxiv.org/html/2402.05930)). The paper lists both a CPU and a GPU without saying which one ran the ranker, so treat the speed ratio as the finding, not the milliseconds. The result supports DOMPilot's central bet: a MiniLM-sized model loses only a few points of recall to DeBERTa-base on real pages.

None of the papers found does what DOMPilot does end to end: a sub-100M encoder, fine-tuned on Mind2Web, that outputs element, operation and value with no second-stage generator and reports official test-split numbers. The nearest small model, GoClick (2026), finds elements from screenshots. Its stated size of 230M conflicts with its model cards (0.3B and 0.8B), and its Mind2Web numbers were not retrieved ([HF Papers](https://huggingface.co/papers/2604.23941)). This gap helps DOMPilot's originality but makes comparison harder. The report has to build its own fair baselines from MindAct's results table.

## Every published Mind2Web pipeline puts a 220M-plus generator behind its ranker

The table below collects text-based results on the original Mind2Web test splits. Every row after the first uses a ranker (usually MindAct's) to shortlist candidates, then a generator or an LLM to make the final choice. Each cell shows element accuracy / step success rate, in percent.

| System | Size | Cross-Task | Cross-Website | Cross-Domain |
|---|---|---|---|---|
| MindAct ranker alone ("classification") | 86M | 26.8 / – | 21.6 / – | 24.5 / – |
| MindAct + Flan-T5-base | 86M + 220M | 43.6 / 41.0 | 32.1 / 29.5 | 33.9 / 31.6 |
| MindAct + Flan-T5-large | 86M + ~780M* | 53.4 / 50.3 | 39.2 / 35.3 | 39.7 / 37.3 |
| MindAct + Flan-T5-XL | 86M + ~3B* | 55.1 / 52.0 | 42.0 / 38.9 | 42.1 / 39.6 |
| MindAct + GPT-4, 3-shot (50-task subsets, top-10 candidates) | API model | 41.6 / 36.2 | 35.8 / 30.1 | 37.1 / 26.4 |
| Dual-VCR, text + visual neighbours | 86M + 220M + frozen ViT | 47.0 / 46.0 | 32.7 / 32.5 | 33.2 / 32.5 |
| Synapse with GPT-3.5 | API model | 34.0 / 30.6 | 29.1 / 24.2 | 29.6 / 26.4 |
| WebGUM-Large | 860M | 55.3 / 51.9 | 43.6 / 39.3 | 42.8 / 40.2 |
| WebGUM-XL | 3B | 57.2 / 53.7 | 45.3 / 41.6 | 43.9 / 41.4 |
| HTML-T5-XL | XL (count not captured) | 60.6 / 57.8 | 47.6 / 42.9 | 50.2 / 48.3 |

Sources: MindAct rows from [Deng et al. 2023](https://arxiv.org/abs/2306.06070); [Kil et al. 2024](https://arxiv.org/abs/2402.04476); [Zheng et al. 2024, Synapse](https://arxiv.org/html/2306.07863v3); [Furuta et al. 2024](https://arxiv.org/abs/2305.11854); [Gur et al. 2024](https://arxiv.org/abs/2307.12856). *The Flan-T5-large and XL sizes come from public model cards; the Mind2Web paper does not state them.

Three patterns matter for DOMPilot:

- **A generator that compares candidates side by side beats a lone ranker by a wide margin.** The same 86M ranker gets 26.8% Cross-Task element accuracy on its own and 43.6% with a 220M Flan-T5-base behind it ([Deng et al. 2023](https://arxiv.org/abs/2306.06070)). DOMPilot gives up that advantage. In return, it is about **13 times smaller than MindAct-base's combined ~306M** and needs no token-by-token decoding. Its official element accuracy will therefore land nearer the classification row than the Flan-T5-large row.
- **Fine-tuning beats prompting.** Zero-shot Flan-T5-XL reaches only 10.8 / 7.8 / 11.7 step success, against 52.0 / 38.9 / 39.6 after fine-tuning. GPT-3.5 with three examples manages 17.4 / 16.2 / 18.6 ([Deng et al. 2023](https://arxiv.org/abs/2306.06070)).
- **The splits behave differently.** On average, models score more than 10 points higher on Cross-Task than on the two unseen-website splits. Whole-task success stays at or below about 10% for every offline system in the table.

Newer screenshot-based agents report results on the Multimodal-Mind2Web variant, such as Explorer-7B at 53.2 / 56.7 / 53.0 step success ([Pahuja et al. 2025](https://arxiv.org/abs/2502.11357)). They use images and a partly different evaluation set, so cite them only as context.

This gives DOMPilot's report two fair bars:

- **The floor to beat is the classification row (26.8 / 21.6 / 24.5 element accuracy).** It is the same type of model with four times the parameters.
- **The stretch target is MindAct with Flan-T5-base (41.0 / 29.5 / 31.6 step success).** It is the cheapest full pipeline that predicts operations and values.

Synapse adds a useful twist. It kept only the ranker's top 3 to 5 elements, which cut candidate recall from 86% to 53% but still raised step success ([Zheng et al. 2024, Synapse](https://arxiv.org/html/2306.07863v3)). The shortlist size is a design choice in its own right, not just a recall number.

### Planners help only when they speak the grounder's language

DOMPilot sits behind a separate planner, and five papers test that kind of split directly.

- **SeeAct** shows why a dedicated grounder is worth building. GPT-4V reached **61.9 / 65.0 / 62.1 step success when handed the correct element** (oracle grounding), but only 39.1 / 32.7 / 42.0 with its best real grounding strategy, a MindAct-style multiple choice. About 54% of the errors in its screenshot-labelling strategy were hallucinated boxes or labels ([Zheng et al. 2024, SeeAct](https://arxiv.org/abs/2401.01614)).
- **UGround's SeeAct-V** is DOMPilot's architecture working on pixels instead of DOM text: the planner describes the target element and a dedicated grounding model finds it. On Multimodal-Mind2Web, GPT-4 with UGround reached 44.8 average element accuracy, against 42.3 for GPT-4 choosing from HTML text, and 46.8 with GPT-4o as the planner. A 2B grounder came within about a point of a 7B one (48.0 vs 49.1; the planner for these rows was not confirmed). The authors report that planning errors, not grounding errors, cause most failures ([Gou et al. 2025](https://arxiv.org/abs/2410.05243)).
- **WebAgent (HTML-T5)** found the same thing with the roles reversed: a small HTML model plans and a 540B model writes the code. Adding the planner raised real-estate task success from **10% to 50%**, and the full system reached 65–80% across three sites. About 70% of the remaining real-estate failures were planning errors ([Gur et al. 2024](https://arxiv.org/abs/2307.12856)).

Plan-and-Act carries the warning. On WebArena-Lite, a fine-tuned executor alone succeeded 36.36% of the time, but putting an off-the-shelf planner in front of it **dropped success to 17.16%**. Success recovered to 48.48% only with a planner trained on plans matched to the executor, plus replanning after every step. The full system, with synthetic data and chain-of-thought, reached 57.58% ([Erdogan et al. 2025](https://arxiv.org/abs/2503.09572)). Replanning alone added 14.6 points with the base executor. The paper's text and its table disagree on how much the first planner adds, so quote the table. One counterpoint, checked only from its abstract, is "From Grounding to Planning" (ECAI 2025). It claims grounding is not a significant bottleneck on Mind2Web; its numbers were not checked ([Shlomov et al. 2025](https://arxiv.org/abs/2409.01927)).

DOMPilot has already hit Plan-and-Act's mismatch problem on a small scale. Run 1 was trained only on task goals and answered "click sign in" by typing into the username field. Run 2 fixed this by training on synthetic step commands ([PROGRESS.md](../PROGRESS.md)). That is the executor half of the fix. The planner half has four parts:

- prompt the planner with examples written in DOMPilot's own command templates;
- show it the current element list;
- replan after each executed step;
- log planner errors separately from grounding errors in the final evaluation.

## Hard negatives and neighbour text are the cheapest accuracy gains

### The 41-way softmax is already right; the negatives are too easy

A **pointwise** loss asks "is this element correct, yes or no?" for each element separately. A **listwise** loss puts the correct element and its negatives into one softmax so they compete. DOMPilot does the second, with 1 target and 40 negatives. The ranking literature favours listwise training, by a small but consistent margin:

- **RankT5:** softmax cross-entropy beat pointwise sigmoid cross-entropy on MS MARCO (**0.4305 vs 0.4216 MRR@10**). It also transferred better to 15 unseen BEIR datasets (0.5241 vs 0.5024 NDCG@10, winning on 11). The advantage appeared only once each training list held about 20–30 documents ([Zhuang et al. 2023](https://arxiv.org/abs/2210.10634)).
- **LCE replication:** MRR@10 rose steadily with group size, from 0.393 at 2 to **0.414 at 32** ([replicate-lce](https://github.com/castorini/replicate-lce)).
- **Original LCE paper:** it beat pointwise training on every first-stage retriever it tried, for example 36.97 → 39.66 MRR@100 behind BM25 ([Gao et al. 2021](https://arxiv.org/abs/2101.08751)).

DOMPilot's 41-candidate list is above RankT5's threshold, so keep the loss. MindAct's pointwise loss with 5 negatives is the weaker choice.

The bigger lever is which negatives fill the list. A **hard negative** is a wrong answer that looks right, such as another "Search" button or a second text box in the same form. Random negatives are mostly easy (footer links, unrelated inputs), so the model learns little from them. Four results show what hard negatives do:

- **DPR:** adding one BM25 hard negative per question to 31 in-batch negatives raised top-5 accuracy from **52.1 to 65.0**. A second hard negative added nothing. BM25 negatives on their own were no better than random at top-20, so the gain came from mixing a few hard negatives into many easy ones ([Karpukhin et al. 2020](https://arxiv.org/abs/2004.04906)).
- **ANCE:** on MS MARCO, random negatives gave 0.261 MRR@10, BM25 negatives 0.299, and negatives mined from the model's own current top results **0.330** ([Xiong et al. 2021](https://arxiv.org/abs/2007.00808)).
- **RocketQA:** hard negatives without cleaning **dropped MRR@10 from 33.32 to 26.03**, because many "negatives" were actually correct answers. The same negatives, filtered by a cross-encoder, raised it to 36.38 ([Qu et al. 2021](https://arxiv.org/abs/2010.08191)).
- **LCE:** negatives should come from the same candidate pool the reranker faces at test time ([Gao et al. 2021](https://arxiv.org/abs/2101.08751)). DOMPilot's same-page negatives already meet this.

Neither MindAct (5 random negatives) nor WebLINX's ranker (no mining) used hard negatives, so they are untested on web elements.

Wrong "negatives" that are actually correct answers are common on web pages. Mind2Web itself treats the visible descendants of a clickable target as acceptable answers ([Deng et al. 2023](https://arxiv.org/abs/2306.06070)). In a flat element list, duplicate "Search" buttons, or a link and the list item that wraps it, look identical. DOMPilot's run 3 already drops negatives that share the target's label, which is a first cleaning step ([HANDOFF.md](../HANDOFF.md)). The next step is to replace part of the 40 random negatives with 5–15 hard ones, chosen from:

- elements whose text overlaps the instruction (a cheap stand-in for BM25);
- elements with the same role, or in the same form;
- after the first epoch, the model's own highest-scoring wrong elements, re-mined once per epoch as ANCE does.

Exclude ancestors and descendants of the target, and anything with the target's text and role. None of the cited papers measured this on DOM elements, so the size of the gain is unknown until DOMPilot measures it. A few points of top-1 element accuracy on dense pages is a reasonable expectation, not a promise.

Two smaller training ideas come from BERT and the first BERT reranker:

- **An explicit "no value" answer.** BERT's SQuAD 2.0 head treats "no answer" as a span at the `[CLS]` token. It predicts a real span only when the best span's score beats the "no answer" score by a threshold tuned on development data ([Devlin et al. 2019](https://arxiv.org/abs/1810.04805)). DOMPilot currently masks the span loss when the value is not in the instruction, which happens for 13–23% of TYPE/SELECT steps ([HANDOFF.md](../HANDOFF.md)). Training an explicit "no value" span instead lets the model say "the value is not in this instruction", which is itself a good reason to hand control back to the planner.
- **Protect the instruction when truncating.** monoBERT, the first BERT passage reranker, capped the query at 64 tokens so long passages could not push it out ([Nogueira and Cho 2019](https://arxiv.org/abs/1901.04085)). Within DOMPilot's 192-token budget, truncate element text before instruction text.

### Five neighbouring labels lift top-1 recall by 12 points

Dual-VCR (CVPR 2024) gives the clearest evidence on how to represent elements for Mind2Web-style ranking. It kept MindAct's DeBERTa ranker and appended the text of each candidate's five nearest neighbouring elements ([Kil et al. 2024](https://arxiv.org/abs/2402.04476)):

| Ranker recall | @1 | @5 | @10 | @50 |
|---|---|---|---|---|
| Without neighbour text | 25.4 | 61.0 | 73.5 | 88.9 |
| With text of 5 neighbours | **37.3** | 70.8 | 79.3 | 89.2 |

Neighbour text helps exactly where DOMPilot needs it: choosing the top-1 element among close candidates. The ablations show how much context to add (Cross-Task element accuracy):

| Context added to each candidate | Element accuracy |
|---|---|
| 0 / 3 / 5 / 10 neighbours | 42.5 / 45.5 / **46.0** / 45.2 |
| No neighbours (baseline) | 42.0 |
| Neighbours taken from the HTML tree | 43.8 |
| Neighbours found by screenshot distance | 44.4 |
| Five random elements | 41.5 |
| The whole HTML document | 38.6 |

Local context helps, while random or excessive context hurts. Neighbours taken from the DOM capture most of the gain from visual neighbours without needing a screenshot. One ablation table reports 46.0 for zero neighbours, which conflicts with the 42.0 baseline elsewhere in the paper.

Other papers point at the same fix from different angles:

- **Gur et al.** found that 30% of a fine-tuned T5's errors on HTML element classification came from snippets that lacked information, and 10% from confusing email and username fields. Attributes such as `type="email"` were among the cues the model used. Making the surrounding snippet too large cut accuracy from 87.7 to 75.8, and removing action history cost about 6.4 points on MiniWoB ([Gur et al. 2023](https://arxiv.org/abs/2210.03945)). DOMPilot's live suite shows the same failure: two of its four misses picked the Username box when asked for the password field ([PROGRESS.md](../PROGRESS.md)).
- **AgentOccam** merged descriptive static text into the interactive elements it labels and turned tables into Markdown. This was worth **+4.7 points** of task success for GPT-4-Turbo on a WebArena subset ([Yang et al. 2024, AgentOccam](https://arxiv.org/abs/2410.13825)).
- **A 2026 preprint on observation reduction** found element text dominant on open-web WebLINX data: removing it cut target coverage by 59.5%, and removing `href` by 16.7%. On enterprise WorkArena pages, `value`, `id` and `class` mattered more ([Enomoto et al. 2026](https://arxiv.org/abs/2605.29397)).

Heavier structure is out of reach rather than wrong:

- **MarkupLM** adds XPath embeddings and pretrains on 24M pages. It beat text-only RoBERTa by about 16 exact-match points on web QA ([Li et al. 2022](https://arxiv.org/abs/2110.08518)).
- **DOM-LM** adds tree-position embeddings. They raised zero-shot extraction F1 from 65.0 to 69.0 without extra pretraining, and to 77.5 with it ([Deng et al. 2022](https://arxiv.org/abs/2201.10608)).

Both need custom embeddings and large pretraining runs.

Screenshots are not needed either:

- **WebGUM**'s HTML-plus-image model beat HTML-only on MiniWoB++ (94.2 vs 88.7%). But feeding white images still gave 90.9% and random screenshots 92.2%, so much of the "visual" gain was not visual ([Furuta et al. 2024](https://arxiv.org/abs/2305.11854)).
- **CC-Net** lost about 75% of its performance without DOM input, and less without pixels ([Humphreys et al. 2022](https://arxiv.org/abs/2202.08137)).

A text-only, CPU-first design is defensible.

The concrete change is a richer element line, for example `[3] input[password] "Password" | near: "Username or email address" "Forgot password?"`. Test it one field at a time on validation and the live suite. Three practical limits apply:

- The extractor and `data_prep.py` must produce identical strings.
- Mind2Web's cleaned HTML strips `id` and `for`, so only the attributes it keeps can be used.
- Neighbour text uses up part of the 192-token budget ([PROGRESS.md](../PROGRESS.md)).

### A bigger encoder is the last lever, not the first

Size matters less than input quality, but it still matters. The evidence:

- **HTML element roles (Gur et al.):** the 24.6M MobileBERT, which is DOMPilot's size class, scored **78.1%**. BERT models from 38.7M to 67M scored 84.4–85.2%, larger BERTs gained nothing more, and T5 models from 0.8B to 3B reached 87.0–87.7% ([Gur et al. 2023](https://arxiv.org/abs/2210.03945)).
- **MiniLM cross-encoders:** within this family, six layers is the sweet spot. On MS MARCO, L6 scores 39.01 MRR@10 at 1,800 documents per second and L12 scores 39.02 at 960, while L4 drops to 37.70 and L2 to 34.85 ([sbert.net](https://www.sbert.net/docs/cross_encoder/pretrained_models.html)). These speeds were measured on a V100 GPU, not a CPU ([model card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2)).
- **The MiniLM paper:** the 6-layer, 384-wide student (22M) scores 72.4 SQuAD 2.0 F1, against 76.4 for the 6-layer, 768-wide one (66M) ([Wang et al. 2020](https://arxiv.org/abs/2002.10957)).
- **ModernBERT:** the 149M base model is no faster than BERT-base on short inputs (148.1 vs 180.4 thousand tokens per second on a GPU) ([Warner et al. 2024](https://arxiv.org/abs/2412.13663)), so it is not a CPU win at DOMPilot's input length.
- **WebGUM:** model capacity beat data volume. Going from Base to Large added about 15 points, while growing demonstrations from 2.8K to 347K added 1.5 ([Furuta et al. 2024](https://arxiv.org/abs/2305.11854)).

Try a 40–70M encoder only after hard negatives and neighbour text, and only if the CPU latency budget allows it.

## Official scores are averaged per task and accept any valid element

Mind2Web reports four metrics, and each has a detail that changes the numbers ([Deng et al. 2023](https://arxiv.org/abs/2306.06070)):

- **Element accuracy** compares the chosen element with all acceptable elements, not just one.
- **Operation F1** is a token-level F1 over the predicted operation and its value. It equals plain accuracy for CLICK but gives partial credit to a nearly right TYPE or SELECT value.
- **Step success** requires both the element and the operation to be correct.
- **Task success** requires every step of a task to succeed.

Every step is scored independently, with the correct action history supplied. Step metrics are **averaged per task first, then across tasks** (a macro average). Averaging over all steps at once (a micro average) will not reproduce the published numbers. The test splits are built to measure generalization:

| Split | What is held out | Tasks | Websites |
|---|---|---|---|
| Cross-Task | Random 20% of tasks from the remaining data | 252 | 69 |
| Cross-Website | 10 websites from each remaining top-level domain | 177 | not stated |
| Cross-Domain | The entire Information and Service top-level domains | 912 | 73 |
| Train | Everything else | 1,009 | 73 |

Source: [Deng et al. 2023](https://arxiv.org/abs/2306.06070).

DOMPilot's current validation differs on several points ([PROGRESS.md](../PROGRESS.md)):

- It scores 1 target against 40 random negatives.
- Its tasks come from websites that also appear in training, so it approximates Cross-Task only.
- The official test archive is password-protected; instructions for getting it are in the Mind2Web repository.

A fair evaluation runs two settings on each official split:

1. **Full-page setting.** DOMPilot scores every element left after Mind2Web's cleaning step, about 580 per page; the target survives cleaning 94.7% of the time. Compare it with the classification row and with the ranker's recall curve: Recall@1/5/10/50 of 25.4 / 61.0 / 73.5 / 88.9. Dual-VCR reports that curve without naming the split; the matching 88.9 suggests Cross-Task ([Kil et al. 2024](https://arxiv.org/abs/2402.04476)).
2. **Top-50 setting.** DOMPilot re-ranks MindAct's own top-50 candidates and is compared with the MindAct + Flan-T5 rows. Count any step whose target is missing from the 50 as a failure, because a target outside the candidate pool can never be picked.

The project already has `scores_all_data.pkl`, MindAct's candidate scores from the dataset page ([HANDOFF.md](../HANDOFF.md)). Confirm that it covers the three test splits before relying on it. Before the final run, read `src/action_prediction/metric.py` in the Mind2Web repository to confirm whether "operation correct" for step success means an exact value match. The paper does not say.

Three more reporting choices keep the comparison honest:

- **Report goal mode and step-command mode separately.** The official splits contain only task goals, so they measure goal mode. The step-command mode the planner actually uses needs its own test. Options are fresh live cases never used during development, or Pasupat et al.'s command dataset as an external check; note that it scores whole pages averaging 1,051 elements ([Pasupat et al. 2018](https://arxiv.org/abs/1808.09132)).
- **State the offline limitation.** Mind2Web evaluates against saved page snapshots, so a valid alternative path counts as a failure. For that reason, SeeAct found success on live websites well above the offline estimates ([Zheng et al. 2024, SeeAct](https://arxiv.org/abs/2401.01614)).
- **Report latency.** No Mind2Web paper does.

Latency is where retrieve-then-rerank, a standard pattern from search systems, becomes practical. DOMPilot measured **90–283 ms for 14–32 elements and 1.19 s for 136 elements** on a laptop CPU ([PROGRESS.md](../PROGRESS.md)). That is under 10 ms per element, so a 2,500-element page would take about 20 seconds. Search systems solve this with two stages: a cheap first stage shortlists the top K candidates, and the cross-encoder scores only those. Two papers measured the payoff:

- **ANCE:** dense retrieval took 11.6 ms per query against **1.15 s for BERT reranking**, while the reranker stayed more accurate (0.742 vs 0.648 NDCG@10) ([Xiong et al. 2021](https://arxiv.org/abs/2007.00808)).
- **monoBERT/duoBERT:** about a fifth of the reranking inferences delivered more than half the gain ([Nogueira et al. 2019](https://arxiv.org/abs/1910.14424)).

For DOMPilot, a word-overlap or MiniLM-L2 shortlist of 30–50 elements in front of the existing MiniLM-L6 keeps the cost near half a second. The report must also measure the shortlist's recall@K, because a target dropped in stage one cannot be recovered. If a shortlist is added, LCE advises drawing training negatives from it ([Gao et al. 2021](https://arxiv.org/abs/2101.08751)). WebLINX's 916 vs 186 ms is the published reference point to place DOMPilot's numbers against ([Lù et al. 2024](https://arxiv.org/html/2402.05930)).

## Temperature scaling makes confidence honest; a risk-coverage curve sets the threshold

A model is **calibrated** when its confidence matches how often it is right: of all steps where DOMPilot says 0.9, about 90% should be correct. **Expected calibration error (ECE)** measures the mismatch. It groups predictions into confidence bins and averages the gap between each bin's accuracy and its mean confidence. Guo et al. (ICML 2017) made this the standard tool and found three things ([Guo et al. 2017](https://arxiv.org/abs/1706.04599)):

- Modern deep networks are overconfident, even as they grow more accurate.
- **Temperature scaling**, which divides all logits by one number T fitted on held-out data, was the best simple fix. It does not change which answer wins, so accuracy is untouched. It cut a CIFAR-100 ResNet-110's ECE from 16.53% to 1.26%, and a sentiment model's from 6.63% to 1.84%.
- Matrix scaling, which has many more parameters, overfit (25.49%).

Their protocol uses 15 equal-width bins.

Fine-tuned transformer encoders, DOMPilot's model family, start out better calibrated but break when the data shifts. Desai and Durrett measured BERT and RoBERTa ([Desai and Durrett 2020](https://arxiv.org/abs/2003.07892)):

- **In-domain:** ECE of **1.8–2.7%, falling to 0.8–1.1% after temperature scaling**.
- **Out-of-domain:** ECE of 3.6–12.6%, and a temperature fitted in-domain barely helped (BERT on HellaSWAG: 12.62 → 12.83).
- **Fitted temperatures:** they stayed near 1.0–1.4 in-domain but reached 2.8–3.6 under shift, so T itself works as a cheap shift detector.
- **Label smoothing** at 0.1 cut RoBERTa's HellaSWAG ECE from 11.93 to 2.14, but worsened in-domain ECE (6.38 vs 1.93 on SNLI).

For DOMPilot, unseen websites are the out-of-domain case, so calibration has to be fitted and reported on websites the model never trained on. No paper reports calibration for MiniLM cross-encoders, so these numbers are a starting expectation, not a prediction.

The ECE number itself needs care:

- Bin count and binning scheme change ECE values and even the ranking of calibration methods; Nixon et al. recommend equal-mass bins ([Nixon et al. 2019](https://arxiv.org/abs/1904.01685)).
- Equal-mass bins are less biased than equal-width ones ([Roelofs et al. 2020](https://arxiv.org/abs/2012.08668)).
- Scaling methods are less calibrated than the simple ECE estimate suggests ([Kumar et al. 2019](https://arxiv.org/abs/1909.10155)).

So report four numbers: 15-bin equal-width ECE (for comparison with Guo), equal-mass ECE, Brier score and negative log-likelihood. Add bootstrap confidence intervals, and print the bin counts on the reliability diagram.

DOMPilot's confidence, p(target) × p(op), raises a problem none of these papers covers. A product of two probabilities equals the probability that both are right only if two conditions hold: each head is calibrated, and their errors are independent. The two heads share one encoder, so a page the model misreads tends to break both. This is an inference from basic probability, not a published result, but the remedy is simple:

1. Define correctness as the joint event: right element AND right operation AND, for TYPE/SELECT, right value.
2. Fit one temperature per head.
3. Fit a final one-variable logistic (Platt) calibration of the product against that joint event.

The element softmax runs over a variable number of candidates, so also check calibration separately for small and large pages. If they differ, the next step is a small calibrator that takes candidate count as an input, in the style of Kamath et al.

Calibration makes the number interpretable; **selective prediction** decides when to act on it. Sort steps by confidence and act only on the most confident fraction (the **coverage**). Then measure the error rate among those steps (the **selective risk**). The resulting risk-coverage curve, and the area under it (AURC, lower is better), are the standard summary ([Geifman and El-Yaniv 2017](https://arxiv.org/abs/1705.08500)). Geifman and El-Yaniv's SGR algorithm picks the threshold using a statistical upper bound on risk rather than the raw estimate. It guaranteed, for example, **2% top-5 error on ImageNet with 99.9% probability at about 60% coverage**. Kamath et al. showed that plain max-probability confidence is overconfident on out-of-domain questions. A random-forest calibrator on seven simple features (lengths plus the top-5 probabilities) raised coverage at 80% accuracy from **48.23% to 56.06%** ([Kamath et al. 2020](https://arxiv.org/abs/2006.09462)). Three papers keep expectations grounded:

- Temperature scaling leaves the confidence ranking unchanged, so it barely moves the risk-coverage curve ([Xin et al. 2021](https://aclanthology.org/2021.acl-long.84/)).
- Across 17 datasets, no method consistently beat plain max-probability ([Varshney et al. 2022](https://aclanthology.org/2022.findings-acl.158/)).
- For classifier cascades, deferring when the max probability is low (Chow's rule) is "remarkably hard to" beat ([Gupta et al. 2024](https://arxiv.org/abs/2404.10136)).

DOMPilot's default deferral rule, a threshold on its own confidence, is therefore well supported.

Work on deferral in agents is recent and mostly screenshot-based. **SafeGround (2026) is the closest published analogue of DOMPilot's design.** It estimates a GUI grounding model's uncertainty, picks a threshold on held-out data with a statistical guarantee on the error rate, and passes uncertain clicks to Gemini. It reached 58.66% on ScreenSpot-Pro at risk level 0.34, **5.38 points better than Gemini alone**, so the cascade improved accuracy rather than only saving cost ([Wang et al. 2026](https://arxiv.org/abs/2602.02419)). Other relevant findings:

- **KnowNo** turned an LLM planner's option probabilities into conformal prediction sets and asked a human only when the set held more than one option. It needed 10–24% less help at a guaranteed success level ([Ren et al. 2023](https://arxiv.org/abs/2307.01928)). For DOMPilot, a set of several elements is a ready-made "did you mean A or B?" question.
- **Argus**, a NeurIPS 2026 benchmark of 27 uncertainty methods for computer-use agents, found that method rankings transfer across datasets for one model but not across model types. DOMPilot must calibrate its own model rather than borrow thresholds ([Kumar et al. 2026](https://arxiv.org/abs/2606.25760)).
- **HyperClick** found that trained GUI grounders' confidences were "poorly aligned" with correctness ([Zhang et al. 2025](https://arxiv.org/abs/2510.27266)).
- **The planner side is no safer.** The best of 17 LLM agents judged when not to act correctly only **59.5%** of the time ([Liu et al. 2026](https://arxiv.org/abs/2607.10059)), and web-search tools make tool-using agents systematically overconfident ([Xuan et al. 2026](https://arxiv.org/abs/2601.07264)). The fallback planner is not automatically a safe judge.
- **Cost:** FrugalGPT (up to 98% cost reduction at GPT-4 quality) ([Chen et al. 2023](https://arxiv.org/abs/2305.05176)) and RouteLLM (over 2x cost reduction) ([Ong et al. 2024](https://arxiv.org/abs/2406.18665)) show the savings from routing between small and large models.

Finally, Jev's "RLCD" calibration method, which inspired DOMPilot, has no paper. Secondary sources say only a blog post describes it ([envisioning.com](https://www.envisioning.com/vocab/rlcd-reinforcement-learning-for-calibrated-decisions)). Do not confuse it with the unrelated ICLR 2024 alignment method that uses the same acronym ([Yang et al. 2024, RLCD](https://arxiv.org/abs/2307.12950)). DOMPilot can claim to use published, checkable tools that Jev's materials do not document.

The full recipe:

1. **Make a calibration split.** Hold out a set of training websites, because DOMPilot's current validation shares all its websites with training and can only show in-domain calibration.
2. **Log every step:** both heads' logits, the correct answers and the candidate count.
3. **Fit on the calibration split only:** the temperatures and the final Platt step.
4. **Plot and report:** the reliability diagram, the risk-coverage curve, and coverage at 90% and 95% step accuracy.
5. **Choose the action threshold τ_act:** the lowest confidence whose one-sided Clopper-Pearson upper bound on error stays under the target. This is a simplified version of SGR.
6. **Add a second, lower threshold τ_ask.** The runtime acts above τ_act, hands the step to the planner between the two thresholds, and asks the user below τ_ask. This two-threshold scheme is engineering judgment; no paper sets both thresholds together.
7. **Use a stricter threshold for irreversible operations**, such as submit or pay.
8. **Measure the planner on deferred steps**, then compute system accuracy = coverage × accuracy on acted steps + (1 − coverage) × planner accuracy on deferred steps.

Per-step risk compounds: 95% per step is about 0.95ⁿ over an n-step task. The two core measurements fit in a few lines:

```python
import numpy as np

def ece(conf, correct, n_bins=15):                 # Guo et al. 2017
    conf, correct = np.asarray(conf), np.asarray(correct, float)
    edges = np.linspace(0, 1, n_bins + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        in_bin = (conf > lo) & (conf <= hi)
        if in_bin.any():
            total += in_bin.mean() * abs(correct[in_bin].mean() - conf[in_bin].mean())
    return total                                    # x100 for percent

def risk_coverage(conf, correct):                   # Geifman and El-Yaniv 2017
    order = np.argsort(-np.asarray(conf))           # most confident first
    hits = np.asarray(correct, float)[order]
    k = np.arange(1, len(hits) + 1)
    coverage, risk = k / len(hits), 1 - np.cumsum(hits) / k
    return coverage, risk, risk.mean()              # last value = AURC, lower is better
```

Here `conf` is p(target) × p(op) for each step, and `correct` is the joint event (element, operation and value all right).

## Conclusion

The literature changes what DOMPilot can claim. "Beats MindAct" is not a realistic claim for a 22.7M single-pass model: even MindAct's 86M ranker loses about 17 points of element accuracy when it has to decide alone. Three narrower claims are both defensible and measurable:

- how much of a two-stage pipeline's accuracy a model a quarter the size of its ranker keeps on the official splits;
- how much faster it runs on a CPU;
- whether it knows when it is wrong.

The third claim has no published precedent for DOM-based agents; SafeGround and its relatives work on screenshots. That makes calibrated deferral the most original part of the project, not an add-on.

A second pattern runs through every paper reviewed. The gains came far more from what the model sees than from architecture: which negatives, how much local context, which candidate pool, and how the planner phrases each step. DOMPilot's own history agrees: most run-2 step-command errors turned out to be badly generated training commands, not model mistakes ([PROGRESS.md](../PROGRESS.md)). The order of work follows from that:

1. Build the official evaluation first, so every later change is measured the way the report will measure it.
2. Add hard negatives and neighbour text. Each is a data change that leaves the model untouched.
3. Calibrate last, on the final model and on websites it never saw.
4. Treat a larger encoder as the fallback.

The 0.93 step-command score measures a synthetic task, and the official splits can test only goal mode. So the claim that DOMPilot works behind a real planner will rest on fresh live tests and planner-alignment evidence, not on Mind2Web numbers alone.

## Annotated reading list with exact citations

Within each table, papers are ordered by how much they matter to DOMPilot; the first three of each table are the minimum reading. Where only surnames appear, the research notes verified surnames only, so copy given names from the linked page before formatting a bibliography. Venues marked "unverified" could not be confirmed from a primary source.

### A. Closest to DOMPilot (read first)

| # | Paper | Authors | Venue, year | ID | What it did, and why DOMPilot cares |
|---|---|---|---|---|---|
| A1 | Mind2Web: Towards a Generalist Agent for the Web | Xiang Deng, Yu Gu, Boyuan Zheng, Shijie Chen, Samuel Stevens, Boshi Wang, Huan Sun, Yu Su | NeurIPS 2023, Datasets and Benchmarks Track | [arXiv:2306.06070](https://arxiv.org/abs/2306.06070) | Built DOMPilot's training data, its metrics and the MindAct baseline. The DeBERTa cross-encoder ranker is the closest published design, and its lone-ranker row (26.8 / 21.6 / 24.5 element accuracy) is the floor to beat. Read §3, §4 and Appendix C. |
| A2 | Mapping Natural Language Commands to Web Elements | Panupong Pasupat, Tian-Shun Jiang, Evan Zheran Liu, Kelvin Guu, Percy Liang | EMNLP 2018, pp. 4970–4976 | [arXiv:1808.09132](https://arxiv.org/abs/1808.09132) | First command-to-element benchmark (51,663 commands). Its best model reached 56.05% with a softmax over all page elements, and element text was the dominant signal. Precedent for DOMPilot's step-command mode. |
| A3 | WebLINX: Real-World Website Navigation with Multi-Turn Dialogue | Xing Han Lù, Zdeněk Kasner, Siva Reddy | ICML 2024, PMLR 235:33007–33056 | [arXiv:2402.05930](https://arxiv.org/abs/2402.05930) | 2,337 demonstrations on 155 websites. Its MiniLM bi-encoder ranker came within about 3 points of MindAct's DeBERTa recall at 186 vs 916 ms per turn, the only published ranker latency comparison. |
| A4 | Dual-View Visual Contextualization for Web Navigation | Jihyung Kil, Chan Hee Song, Boyuan Zheng, Xiang Deng, Yu Su, Wei-Lun Chao | CVPR 2024 | [arXiv:2402.04476](https://arxiv.org/abs/2402.04476) | Adding the text of five neighbouring elements to each candidate raised ranker Recall@1 from 25.4 to 37.3; DOM neighbours nearly match visual ones. A direct template for DOMPilot's element line. |
| A5 | Navigating the Digital World as Humans Do: Universal Visual Grounding for GUI Agents (UGround, SeeAct-V) | Boyu Gou, Ruohan Wang, Boyuan Zheng, Yanan Xie, Cheng Chang, Yiheng Shu, Huan Sun, Yu Su | ICLR 2025 (Oral) | [arXiv:2410.05243](https://arxiv.org/abs/2410.05243) | LLM planner plus dedicated grounder: DOMPilot's architecture with pixels instead of DOM text. A 2B grounder nearly matched a 7B one, and planning errors caused most failures. |
| A6 | GPT-4V(ision) is a Generalist Web Agent, if Grounded (SeeAct) | Boyuan Zheng, Boyu Gou, Jihyung Kil, Huan Sun, Yu Su | ICML 2024, PMLR 235:61349–61385 | [arXiv:2401.01614](https://arxiv.org/abs/2401.01614) | Oracle grounding lifted GPT-4V from 32.7–42.0 to 61.9–65.0 step success, the case for a dedicated grounder. Also documents the gap between offline and live evaluation. |
| A7 | Plan-and-Act: Improving Planning of Agents for Long-Horizon Tasks | Lutfi Eren Erdogan, Nicholas Lee, Sehoon Kim, Suhong Moon, Hiroki Furuta, Gopala Anumanchipalli, Kurt Keutzer, Amir Gholami | ICML 2025 | [arXiv:2503.09572](https://arxiv.org/abs/2503.09572) | A mismatched planner cut a fine-tuned executor's success from 36.36% to 17.16%; aligned plans and replanning fixed it. Guides how DOMPilot's planner should phrase steps. |
| A8 | SafeGround: Know When to Trust GUI Grounding Models via Uncertainty Calibration | Wang, Fan, Wang | arXiv preprint, Feb 2026 (not peer-reviewed) | [arXiv:2602.02419](https://arxiv.org/abs/2602.02419) | Small grounder plus a calibrated threshold, with uncertain clicks passed to Gemini, scored 5.38 points above Gemini alone. The closest published analogue of DOMPilot's deferral. |

### B. Web agents, HTML models and planner splits (context)

| # | Paper | Authors | Venue, year | ID | What it did, and why DOMPilot cares |
|---|---|---|---|---|---|
| B1 | A Real-World WebAgent with Planning, Long Context Understanding, and Program Synthesis (HTML-T5) | Izzeddin Gur, Hiroki Furuta, Austin Huang, Mustafa Safdari, Yutaka Matsuo, Douglas Eck, Aleksandra Faust | ICLR 2024 (Oral) | [arXiv:2307.12856](https://arxiv.org/abs/2307.12856) | A small HTML model plans and a 540B model writes code; planning lifted real-estate success from 10% to 50%. HTML-T5-XL is the strongest text-only Mind2Web result here (57.8 Cross-Task step success). |
| B2 | Multimodal Web Navigation with Instruction-Finetuned Foundation Models (WebGUM) | Hiroki Furuta, Kuang-Huei Lee, Ofir Nachum, Yutaka Matsuo, Aleksandra Faust, Shixiang Shane Gu, Izzeddin Gur | ICLR 2024 | [arXiv:2305.11854](https://arxiv.org/abs/2305.11854) | Flan-T5 plus a ViT image encoder, 310M–3B. Shows that model capacity beats data volume, and that much of the screenshot gain survives with blank images. |
| B3 | Understanding HTML with Large Language Models | Izzeddin Gur, Ofir Nachum, Yingjie Miao, Mustafa Safdari, Austin Huang, Aakanksha Chowdhery, Sharan Narang, Noah Fiedel, Aleksandra Faust | Findings of EMNLP 2023, pp. 2803–2821 | [arXiv:2210.03945](https://arxiv.org/abs/2210.03945) | Fine-tuned LMs on raw HTML. A 24.6M encoder scored 78.1% on element-role classification, against 84–85% for 39–67M BERTs. Its error analysis motivates adding `type` attributes. |
| B4 | AgentOccam: A Simple Yet Strong Baseline for LLM-Based Web Agents | Ke Yang, Yao Liu, Sapana Chaudhary, Rasool Fakoor, Pratik Chaudhari, George Karypis, Huzefa Rangwala | arXiv 2024 (ICLR 2025 unverified) | [arXiv:2410.13825](https://arxiv.org/abs/2410.13825) | Folding nearby static text into interactive element labels added 4.7 points of task success. Supports extending DOMPilot's label fallback chain. |
| B5 | Synapse: Trajectory-as-Exemplar Prompting with Memory for Computer Control | Longtao Zheng, Rundong Wang, Xinrun Wang, Bo An | ICLR 2024 | [arXiv:2306.07863](https://arxiv.org/abs/2306.07863) | Shrinking MindAct's candidate list to the top 3–5 cut recall from 86% to 53% yet raised step success. Shortlist size is a design choice in its own right. |
| B6 | MarkupLM: Pre-training of Text and Markup Language for Visually Rich Document Understanding | Junlong Li, Yiheng Xu, Lei Cui, Furu Wei | ACL 2022, pp. 6078–6087 | [arXiv:2110.08518](https://arxiv.org/abs/2110.08518) | XPath embeddings plus 24M-page pretraining beat text-only RoBERTa by about 16 exact-match points on web QA. Shows why structure helps, and why it is costly. |
| B7 | DOM-LM: Learning Generalizable Representations for HTML Documents | Xiang Deng, Prashant Shiralkar, Colin Lockard, Binxuan Huang, Huan Sun | arXiv preprint 2022 (no peer-reviewed venue found) | [arXiv:2201.10608](https://arxiv.org/abs/2201.10608) | Tag, attribute and tree-position embeddings raised zero-shot extraction F1 from 65.0 to 77.5. Its tag and class/id signals can go into a flat text line. |
| B8 | A Data-Driven Approach for Learning to Control Computers (CC-Net) | Peter Humphreys, David Raposo, Toby Pohlen, Gregory Thornton, Rachita Chhaparia, Alistair Muldal, Josh Abramson, Petko Georgiev, Adam Santoro, Timothy Lillicrap | arXiv 2022 (ICML 2022 unverified) | [arXiv:2202.08137](https://arxiv.org/abs/2202.08137) | Trained on 2.4M MiniWoB++ demonstrations with a flat DOM element list. Removing the DOM cost about 75% of performance, so a flat element list carries most of the signal. |
| B9 | Revisiting Observation Reduction for Web Agents | Masafumi Enomoto, Ryoma Obara, Haochen Zhang, Masafumi Oyamada | arXiv preprint, May 2026 | [arXiv:2605.29397](https://arxiv.org/abs/2605.29397) | Element text dominates on open-web pages, while `value`/`id`/`class` matter more on enterprise apps. Use it to rank which attributes to add next. |
| B10 | Explorer: Scaling Exploration-driven Web Trajectory Synthesis for Multimodal Web Agents | Pahuja, Lu, Rosset, Gou, Mitra, Whitehead, Su, Awadallah | Findings of ACL 2025 | [arXiv:2502.11357](https://arxiv.org/abs/2502.11357) | 4B and 7B screenshot agents reach about 50–54 average step success on Multimodal-Mind2Web. Cite as context only, since it uses a different input and evaluation set. |
| B11 | From Grounding to Planning: Benchmarking Bottlenecks in Web Agents | Shlomov et al. | ECAI 2025 | [arXiv:2409.01927](https://arxiv.org/abs/2409.01927) | Claims grounding is not a significant bottleneck on Mind2Web. Only the abstract was checked; read it as the counter-argument to SeeAct. |
| B12 | GoClick: Lightweight Element Grounding Model for Autonomous GUI Interaction | Hongxin Li, Yuntao Chen, Zhaoxiang Zhang | arXiv preprint, Apr 2026 | [arXiv:2604.23941](https://arxiv.org/abs/2604.23941) | Small screenshot-based grounder aimed at fast inference. Its stated size (230M) conflicts with its model cards, and its Mind2Web numbers were not retrieved. |

### C. Ranking and encoder foundations

| # | Paper | Authors | Venue, year | ID | What it did, and why DOMPilot cares |
|---|---|---|---|---|---|
| C1 | BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding | Devlin, Chang, Lee, Toutanova | NAACL 2019 | [arXiv:1810.04805](https://arxiv.org/abs/1810.04805) | Defines sentence-pair input and the SQuAD start/end span head that DOMPilot's value head copies, including the SQuAD 2.0 "no answer" span at `[CLS]`. |
| C2 | MiniLM: Deep Self-Attention Distillation for Task-Agnostic Compression of Pre-Trained Transformers | Wang, Wei, Dong, Bao, Yang, Zhou | NeurIPS 2020 | [arXiv:2002.10957](https://arxiv.org/abs/2002.10957) | The distillation method behind DOMPilot's encoder; the 22M, 6×384 student keeps most of BERT-base's accuracy. |
| C3 | Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks | Reimers, Gurevych | EMNLP-IJCNLP 2019 | [arXiv:1908.10084](https://arxiv.org/abs/1908.10084) | The clearest explanation of cross-encoder vs bi-encoder trade-offs (65 hours vs 5 seconds; 6–7 points worse generalization for bi-encoders). |
| C4 | Rethink Training of BERT Rerankers in Multi-Stage Retrieval Pipeline (LCE) | Gao, Dai, Callan | ECIR 2021 | [arXiv:2101.08751](https://arxiv.org/abs/2101.08751) | Listwise softmax over 1 positive plus "localized" negatives beats pointwise training. The direct ancestor of DOMPilot's loss. |
| C5 | RankT5: Fine-Tuning T5 for Text Ranking with Ranking Losses | Zhuang, Qin, Jagerman, Hui, Ma, Lu, Ni, Wang, Bendersky | SIGIR 2023 | [arXiv:2210.10634](https://arxiv.org/abs/2210.10634) | Softmax loss beats pointwise in-domain and on 11 of 15 unseen datasets, once lists hold about 20–30 items. |
| C6 | Dense Passage Retrieval for Open-Domain Question Answering (DPR) | Karpukhin, Oğuz, Min, Lewis, Wu, Edunov, Chen, Yih | EMNLP 2020 | [arXiv:2004.04906](https://arxiv.org/abs/2004.04906) | One BM25 hard negative mixed with in-batch negatives raised top-5 accuracy from 52.1 to 65.0. The canonical evidence for hard negatives. |
| C7 | Approximate Nearest Neighbor Negative Contrastive Learning for Dense Text Retrieval (ANCE) | L. Xiong, C. Xiong, Li, Tang, Liu, Bennett, Ahmed, Overwijk | ICLR 2021 | [arXiv:2007.00808](https://arxiv.org/abs/2007.00808) | Mining negatives from the model's own current top results beats random and BM25 negatives. Also gives reranking-vs-retrieval latency (1.15 s vs 11.6 ms). |
| C8 | RocketQA: An Optimized Training Approach to Dense Passage Retrieval for Open-Domain Question Answering | Qu, Ding, Liu, Liu, Ren, Zhao, Dong, Wu, Wang | NAACL 2021 | [arXiv:2010.08191](https://arxiv.org/abs/2010.08191) | Uncleaned hard negatives dropped MRR@10 from 33.32 to 26.03, and cleaned ones raised it to 36.38. The reason to filter look-alike positives. |
| C9 | Passage Re-ranking with BERT | Nogueira, Cho | arXiv preprint 2019 | [arXiv:1901.04085](https://arxiv.org/abs/1901.04085) | The first BERT cross-encoder reranker (monoBERT), with query truncation to 64 tokens. |
| C10 | Multi-Stage Document Ranking with BERT | Nogueira, Yang, Cho, Lin | arXiv preprint 2019 | [arXiv:1910.14424](https://arxiv.org/abs/1910.14424) | The retrieve-then-rerank pipeline and its cost model; about a fifth of the inferences gives more than half the gain. |
| C11 | Squeezing Water from a Stone: A Bag of Tricks for Further Improving Cross-Encoder Effectiveness for Reranking | Pradeep, Liu, Zhang, Li, Yates, Lin | ECIR 2022 | no arXiv; DOI 10.1007/978-3-030-99736-6_44; numbers in [replicate-lce](https://github.com/castorini/replicate-lce) | Replicates LCE on ELECTRA-base; group size from 2 to 32 raised MRR@10 steadily (0.393 → 0.414). |
| C12 | Smarter, Better, Faster, Longer: A Modern Bidirectional Encoder for Fast, Memory Efficient, and Long Context Finetuning and Inference (ModernBERT) | Warner, Chaffin, Clavié, Weller and 10 others | arXiv 2024 (conference version unverified) | [arXiv:2412.13663](https://arxiv.org/abs/2412.13663) | Modern 149M/395M encoders with 8,192-token context. No faster than BERT-base on short inputs, so not a CPU upgrade for DOMPilot. |
| C13 | cross-encoder/ms-marco-MiniLM-L6-v2 (model card) | Sentence-Transformers | Hugging Face model card | [model card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2) | DOMPilot's actual starting checkpoint: 22.7M parameters, 39.01 MRR@10 on MS MARCO; speeds measured on a V100 GPU. Cite as software, not as a paper. |

### D. Calibration, selective prediction and deferral

| # | Paper | Authors | Venue, year | ID | What it did, and why DOMPilot cares |
|---|---|---|---|---|---|
| D1 | On Calibration of Modern Neural Networks | Guo, Pleiss, Sun, Weinberger | ICML 2017 | [arXiv:1706.04599](https://arxiv.org/abs/1706.04599) | Defined ECE and reliability diagrams as the standard tools and showed one-parameter temperature scaling fixes most overconfidence. |
| D2 | Calibration of Pre-trained Transformers | Desai, Durrett | EMNLP 2020 | [arXiv:2003.07892](https://arxiv.org/abs/2003.07892) | BERT/RoBERTa are well calibrated in-domain (about 2% ECE) but not out-of-domain (up to 12.6%). Explains why DOMPilot must calibrate on unseen websites. |
| D3 | Selective Classification for Deep Neural Networks | Geifman, El-Yaniv | NIPS 2017 (per common citation; arXiv has no venue) | [arXiv:1705.08500](https://arxiv.org/abs/1705.08500) | Defines coverage and selective risk, and gives the SGR algorithm for choosing a threshold with a guaranteed risk bound. |
| D4 | Selective Question Answering under Domain Shift | Kamath, Jia, Liang | ACL 2020 | [arXiv:2006.09462](https://arxiv.org/abs/2006.09462) | Max-probability confidence fails under shift; a 7-feature random-forest calibrator raised coverage at 80% accuracy from 48.2% to 56.1%. |
| D5 | The Art of Abstention: Selective Prediction and Error Regularization for Natural Language Processing | Xin, Tang, Yu, Lin | ACL 2021 | [ACL 2021.acl-long.84](https://aclanthology.org/2021.acl-long.84/) | Explains why temperature scaling fixes calibration but not ranking, and so does not improve the risk-coverage curve. |
| D6 | Investigating Selective Prediction Approaches Across Several Tasks in IID, OOD, and Adversarial Settings | Varshney, Mishra, Baral | Findings of ACL 2022 | [ACL 2022.findings-acl.158](https://aclanthology.org/2022.findings-acl.158/) | Across 17 datasets, no method consistently beats plain max-probability. Any fancier confidence score must beat that baseline. |
| D7 | Language Model Cascades: Token-level uncertainty and beyond | Gupta, Narasimhan, Jitkrittum, Rawat, Menon, Kumar | arXiv 2024 | [arXiv:2404.10136](https://arxiv.org/abs/2404.10136) | For classifier cascades, deferring on low max-probability (Chow's rule) is hard to beat. Supports DOMPilot's simple threshold. |
| D8 | Measuring Calibration in Deep Learning | Nixon, Dusenberry, Jerfel, Nguyen, Liu, Zhang, Tran | arXiv 2019 (CVPR 2019 workshop unverified) | [arXiv:1904.01685](https://arxiv.org/abs/1904.01685) | ECE values and method rankings change with binning; recommends equal-mass bins. |
| D9 | Verified Uncertainty Calibration | Kumar, Liang, Ma | arXiv 2019 (NeurIPS 2019 unverified) | [arXiv:1909.10155](https://arxiv.org/abs/1909.10155) | Scaling methods are less calibrated than reported, and binning needs many samples. A reason to report confidence intervals. |
| D10 | Mitigating Bias in Calibration Error Estimation | Roelofs, Cain, Shlens, Mozer | arXiv 2020 (AISTATS 2022 unverified) | [arXiv:2012.08668](https://arxiv.org/abs/2012.08668) | Equal-mass bins give less biased ECE estimates; proposes ECE_sweep. |
| D11 | Robots That Ask For Help: Uncertainty Alignment for Large Language Model Planners (KnowNo) | Ren et al. | CoRL 2023 (Oral) | [arXiv:2307.01928](https://arxiv.org/abs/2307.01928) | Conformal prediction sets decide when to ask a human, needing 10–24% less help at a guaranteed success rate. A model for DOMPilot's "ask the user" tier. |
| D12 | Uncertainty Quantification for Computer-Use Agents: A Benchmark across Vision-Language Models and GUI Grounding Datasets (Argus) | Kumar et al. | NeurIPS 2026 (accepted) | [arXiv:2606.25760](https://arxiv.org/abs/2606.25760) | 27 uncertainty methods compared across models and datasets. Thresholds do not transfer between model types, so DOMPilot must calibrate its own. |
| D13 | Enhancing Trustworthy GUI Grounding via Self-Critiqued Reinforcement Learning (HyperClick) | Zhang et al. | arXiv preprint, Oct 2025 | [arXiv:2510.27266](https://arxiv.org/abs/2510.27266) | Trained GUI grounders' confidences poorly match correctness; it adds a confidence reward to support abstention. |
| D14 | AgentAbstain: Do LLM Agents Know When Not to Act? | Liu et al. | arXiv preprint, Jul 2026 | [arXiv:2607.10059](https://arxiv.org/abs/2607.10059) | The best of 17 LLM agents abstains correctly only 59.5% of the time. The fallback planner needs testing too. |
| D15 | The Confidence Dichotomy: Analyzing and Mitigating Miscalibration in Tool-Use Agents | Xuan, Zeng, Qi, Xiao, Wang, Yokoya | arXiv preprint, Jan 2026 | [arXiv:2601.07264](https://arxiv.org/abs/2601.07264) | Web-search tools make agents overconfident, and a Brier-score reward improves calibration. |
| D16 | FrugalGPT: How to Use Large Language Models While Reducing Cost and Improving Performance | Chen, Zaharia, Zou | arXiv 2023 | [arXiv:2305.05176](https://arxiv.org/abs/2305.05176) | A cascade of LLMs with learned thresholds matched GPT-4 at up to 98% lower cost. The cost framing for small-to-large deferral. |
| D17 | RouteLLM: Learning to Route LLMs with Preference Data | Ong et al. | arXiv 2024 | [arXiv:2406.18665](https://arxiv.org/abs/2406.18665) | Routers trained on human preference data cut cost by over 2x without losing quality. |
| D18 | Confidence-Aware Routing for Large Language Model Reliability Enhancement: A Multi-Signal Approach to Pre-Generation Hallucination Mitigation | Nandakishor M | arXiv preprint, Sep 2025 | [arXiv:2510.01237](https://arxiv.org/abs/2510.01237) | A four-tier routing ladder (local, RAG, larger model, human). Weak evidence: single author, no calibration metrics. Borrow only the ladder idea. |
| D19 | RLCD: Reinforcement Learning from Contrastive Distillation for Language Model Alignment | Kevin Yang, Dan Klein, Asli Celikyilmaz, Nanyun Peng, Yuandong Tian | ICLR 2024 | [arXiv:2307.12950](https://arxiv.org/abs/2307.12950) | Listed only to avoid confusion: this alignment method shares the "RLCD" acronym with Jev's calibration method, which has no paper. |
