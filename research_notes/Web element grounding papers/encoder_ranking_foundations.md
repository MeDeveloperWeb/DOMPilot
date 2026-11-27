# Encoder and ranking foundations for DOMPilot (cross-encoder reranking, distilled encoders, hard negatives, span heads)

Scope: foundational ML papers behind DOMPilot's model parts. Web-agent papers (Mind2Web, MindAct, WebLINX, SeeAct, HTML-T5, MarkupLM) and calibration are out of scope; other researchers cover them.

DOMPilot setup assumed in this note: cross-encoder/ms-marco-MiniLM-L6-v2 (22.7M params). Each step builds (instruction, element line) pairs for 1 target and 40 random same-page negatives, with listwise softmax cross-entropy over the 41 scores. An op head sits on the mean of the target's element tokens, and a SQuAD-style start/end value head runs over the instruction. Confidence = p(target) x p(op). Max length is 192. CPU latency is about 100-400 ms for 15-30 elements and 1.2 s for 136, i.e. roughly 7-13 ms per element. Pages have 15-2,500 elements.

Bibliographic check: venues and years below were confirmed through the Semantic Scholar Graph API batch lookup on 2026-11-11 (DOIs: BERT 10.18653/v1/N19-1423, SBERT 10.18653/v1/D19-1410, RankT5 10.1145/3539618.3592047). Semantic Scholar sometimes gives the arXiv year rather than the conference year; the conference year is used here where the two differ.

| Paper | Authors | Venue / year | arXiv |
|---|---|---|---|
| BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding | Devlin, Chang, Lee, Toutanova | NAACL 2019 | 1810.04805 |
| Passage Re-ranking with BERT | Nogueira, Cho | arXiv preprint 2019 (no peer-reviewed venue listed) | 1901.04085 |
| Multi-Stage Document Ranking with BERT | Nogueira, Yang, Cho, Lin | arXiv preprint 2019 | 1910.14424 |
| MiniLM: Deep Self-Attention Distillation for Task-Agnostic Compression of Pre-Trained Transformers | Wang, Wei, Dong, Bao, Yang, Zhou | NeurIPS 2020 | 2002.10957 |
| Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks | Reimers, Gurevych | EMNLP-IJCNLP 2019 | 1908.10084 |
| Dense Passage Retrieval for Open-Domain Question Answering | Karpukhin, Oğuz, Min, Lewis, Wu, Edunov, Chen, Yih | EMNLP 2020 | 2004.04906 |
| Approximate Nearest Neighbor Negative Contrastive Learning for Dense Text Retrieval (ANCE) | L. Xiong, C. Xiong, Li, Tang, Liu, Bennett, Ahmed, Overwijk | ICLR 2021 | 2007.00808 |
| RocketQA: An Optimized Training Approach to Dense Passage Retrieval for Open-Domain Question Answering | Qu, Ding, Liu, Liu, Ren, Zhao, Dong, Wu, Wang | NAACL 2021 | 2010.08191 |
| Rethink Training of BERT Rerankers in Multi-Stage Retrieval Pipeline (LCE) | Gao, Dai, Callan | ECIR 2021 | 2101.08751 |
| Squeezing Water from a Stone: A Bag of Tricks for Further Improving Cross-Encoder Effectiveness for Reranking | Pradeep, Liu, Zhang, Li, Yates, Lin | ECIR 2022 (Springer DOI 10.1007/978-3-030-99736-6_44) | none found |
| RankT5: Fine-Tuning T5 for Text Ranking with Ranking Losses | Zhuang, Qin, Jagerman, Hui, Ma, Lu, Ni, Wang, Bendersky | SIGIR 2023 | 2210.10634 |
| Smarter, Better, Faster, Longer: A Modern Bidirectional Encoder ... (ModernBERT) | Warner, Chaffin, Clavié, Weller, + 10 others (14 authors) | arXiv 2024. Semantic Scholar lists no conference venue; a later conference version is UNVERIFIED | 2412.13663 |

Sources for the table: [S2 batch API](https://api.semanticscholar.org/graph/v1/paper/batch) and the arXiv pages cited below. The Squeezing Water authors and venue come from a [web search summary](https://uwaterloo.ca/data-systems-group/references/squeezing-water-stone-bag-tricks-further-improving-cross) and the [Springer DOI](https://api.openalex.org/works/doi:10.1007%2F978-3-030-99736-6_44).

---

## Q1. How much do hard negatives improve a ranker compared with random negatives?

### Takeaway
Hard negatives consistently beat random negatives, by about 3-7 points of MRR@10 / top-k accuracy in retrieval. The gain needs three things: (a) a mix with easy or random negatives, (b) removal of false negatives, and (c) negatives "localized" to the candidate distribution the ranker sees at test time. Without denoising, hard negatives can hurt badly: RocketQA dropped from 33.32 to 26.03 MRR@10. For cross-encoder rerankers specifically, the evidence is about where negatives come from (BM25 vs. dense retriever, localized vs. not) plus group size. I found no clean "uniform random over the corpus vs. hard" ablation for cross-encoders.

### Cited Findings

#### DPR: Karpukhin et al., EMNLP 2020, arXiv 2004.04906
- **Proposal:** a dual BERT-base bi-encoder (question encoder + passage encoder) with dot-product similarity. It is trained with negative log-likelihood of 1 positive against a set of negatives, using in-batch negatives plus one BM25 hard negative per question. — [arXiv 2004.04906](https://ar5iv.labs.arxiv.org/html/2004.04906)
- **Negative-type ablation** (NQ dev, retrieval accuracy %, Top-5 / Top-20 / Top-100) — [DPR](https://ar5iv.labs.arxiv.org/html/2004.04906):
  - Random, 7 negatives, no in-batch: 47.0 / 64.3 / 77.8
  - BM25, 7 negatives, no in-batch: 50.0 / 63.3 / 74.8
  - Gold, 7 negatives, no in-batch: 42.6 / 63.1 / 78.3
  - Gold, 31 in-batch: 52.1 / 70.8 / 82.1
  - Gold 31 in-batch + 1 BM25 negative per question (31+32): 65.0 / 77.3 / 84.4. That is +12.9 Top-5 and +6.5 Top-20 over the same setting without the BM25 hard negative.
  - Gold 31 + 2 BM25 negatives (31+64): 64.5 / 76.4 / 84.0. A second hard negative did not help.
  - Gold 127 + BM25(1) (127+128): 65.8 / 78.0 / 84.9
- **Nuance:** BM25-only negatives without in-batch negatives were no better than random at Top-20 (63.3 vs 64.3). The win came from hard negatives mixed with many easy negatives. — [DPR](https://ar5iv.labs.arxiv.org/html/2004.04906)
- **Headline:** NQ test Top-20 is 78.4 for DPR vs 59.1 for BM25, and Top-5 is 65.2 vs 42.9. — [DPR](https://ar5iv.labs.arxiv.org/html/2004.04906)

#### ANCE: Xiong et al., ICLR 2021, arXiv 2007.00808
- **Proposal:** local (in-batch or random) negatives give diminishing gradient norms, which raises gradient variance and slows convergence. ANCE therefore picks hard negatives globally from the whole corpus with an asynchronously refreshed ANN index. An "Inferencer" re-encodes the corpus with a recent checkpoint while the "Trainer" keeps training. The index is refreshed every 10k batches with a 1:1 trainer:inferencer GPU split. For each positive, one negative is sampled uniformly from the ANN top-200. — [arXiv 2007.00808](https://ar5iv.labs.arxiv.org/html/2007.00808)
- **Negative-strategy comparison** for the same dense retriever (MS MARCO passage dev MRR@10; TREC DL passage retrieval NDCG@10) — [ANCE Table 1](https://ar5iv.labs.arxiv.org/html/2007.00808):
  - BM25 (no learning): 0.240; 0.506
  - Rand Neg: 0.261; 0.552
  - NCE Neg: 0.256; 0.539
  - BM25 Neg: 0.299; 0.591
  - DPR-style (BM25 + Rand Neg): 0.311; 0.600
  - ANCE (FirstP): 0.330; 0.648
  - Random to ANCE is +0.069 MRR@10, about 26% relative. Random to BM25 negatives is +0.038.
  - The BERT reranker reference on TREC DL passage reranking is 0.742 NDCG@10, still above every dense retriever.
- Caveat: the ar5iv table headers were garbled. The fetch tool mapped the columns using the BM25 and BERT-reranker rows, so the column assignment is high-confidence but was not checked against the PDF.

#### RocketQA: Qu et al., NAACL 2021, arXiv 2010.08191
- **Proposal:** three training strategies for a dual encoder:
  1. cross-batch negatives, shared across GPUs;
  2. denoised hard negatives, where a cross-encoder (ERNIE 2.0 large) removes likely false negatives from the retriever's top results. Passages scored < 0.1 are kept as negatives and > 0.9 become pseudo-positives, with manual checks showing > 90% accuracy;
  3. data augmentation with cross-encoder pseudo-labels.
  - [arXiv 2010.08191](https://ar5iv.labs.arxiv.org/html/2010.08191)
- **Ablation** (MS MARCO dev MRR@10) — [RocketQA](https://ar5iv.labs.arxiv.org/html/2010.08191):
  - In-batch negatives: 32.39
  - Cross-batch negatives: 33.32
  - Hard negatives without denoising: 26.03, a 7.29-point drop
  - Hard negatives with denoising: 36.38, +3.06 over cross-batch
  - Plus data augmentation: 37.02
  - Full model: MRR@10 37.0, R@50 85.5, R@1000 97.9.
- **How the cross-encoder itself was trained:** negatives were randomly sampled from the dual encoder's top-1000 (MS MARCO) or top-100 (NQ), excluding labeled positives. Positive:negative ratio was 1:4 on MS MARCO and 1:1 on NQ, for 2 epochs at lr 1e-5. — [RocketQA](https://ar5iv.labs.arxiv.org/html/2010.08191)

#### LCE: Gao, Dai, Callan, ECIR 2021, arXiv 2101.08751
- **Proposal:** Localized Contrastive Estimation. Train a BERT reranker with softmax cross-entropy over a group of 1 positive + sampled negatives, where the score is a linear projection of [CLS]. Negatives are drawn from the top m = 100 of the same first-stage retriever the reranker will rerank at test time ("localized"). The authors call rebuilding the training set for the target retriever "critical to ensure robust training." — [arXiv 2101.08751](https://ar5iv.labs.arxiv.org/html/2101.08751)
- **Localization:** pointwise ("Vanilla") training "drops severely" when test-time candidates come from a retriever whose negatives it did not see. LCE is more robust to a train/test retriever mismatch. These results appear only as a heat map with no numbers in the text. — [LCE](https://ar5iv.labs.arxiv.org/html/2101.08751)

#### Squeezing Water from a Stone: Pradeep et al., ECIR 2022 (replication of LCE)
- **Setup:** ELECTRA-Base cross-encoder, MS MARCO passage, MRR@10. Hard negatives and first stage come from BM25 or the dense TCT-ColBERTv2. The numbers are from the authors' replication repository README, not the paper PDF, which could not be parsed. Treat them as the authors' reported numbers; the dev split is not named in the README. — [castorini/replicate-lce](https://github.com/castorini/replicate-lce)
  - TCT-ColBERTv2 negatives: CE (pointwise, 1 negative) 0.365, hinge 0.375, LCE (1 negative) 0.394, LCE (7 negatives) 0.401
  - BM25 negatives: CE 0.378, hinge 0.379, LCE (1) 0.378, LCE (7) 0.391
  - Hard-negative source vs. first stage, written in the README as "HN-FirstStage": BM25-BM25 0.391, TCT-BM25 0.389, BM25-TCT 0.402, TCT-TCT 0.401
- **Paper's conclusion:** aligning the hard-negative retriever with the inference retriever was "less critical on MS MARCO passage" than Gao et al. found on documents. No single trick mattered much alone, but together they gave significant gains. — [UWaterloo DSG page / search summary](https://uwaterloo.ca/data-systems-group/references/squeezing-water-stone-bag-tricks-further-improving-cross)

### Inferences
- DOMPilot's 40 random same-page negatives are already "localized" in LCE's sense: at inference DOMPilot scores every element on the page, so training negatives come from the test candidate pool. Random sampling, though, mostly picks easy negatives (footer links, unrelated inputs). The papers suggest the model will improve most by seeing the confusable elements: same role/tag, overlapping text with the instruction, siblings in the same form or list.
- **Borrow (DPR + ANCE):** keep some random negatives but add 5-15 hard negatives per step. Mine them by (a) lexical overlap of instruction with element text (a cheap BM25 analogue), (b) structural neighbours (same tag/role, same parent form), and (c) after epoch 1, the current model's own top-scoring wrong elements, an ANCE-style re-mine per epoch. ANCE re-mined every 10k batches; DOMPilot can simply re-mine once per epoch on CPU or Colab.
- **Borrow (RocketQA): denoise.** On web pages many "negatives" are really valid, such as duplicate "Search" buttons, the `<a>` and its wrapping `<li>`, or a label and its input. Before using a hard negative, drop elements that share the target's text and role, or that are ancestors or descendants of the target. Otherwise you risk RocketQA's 33.32 to 26.03 collapse.
- **Borrow (LCE):** if DOMPilot adds a stage-1 retriever (see Q2), the cross-encoder's training negatives should come from that retriever's top-K on the same page, not from the whole page.
- Expected gain for DOMPilot cannot be read off these papers, because domains and metrics differ. A reasonable expectation is a few points of top-1 element accuracy, larger on dense pages with many similar elements. This is inference only.

### Gaps
- I found no controlled cross-encoder ablation of uniform random corpus negatives vs. hard negatives with numbers. The LCE localization result is a figure only, and RankT5 and the replication use retriever-sampled negatives throughout. The best direct numeric evidence is from bi-encoders (DPR, ANCE, RocketQA).
- The Squeezing Water numbers come from the GitHub README; the Springer PDF could not be text-extracted here. One README label may be inconsistent: group-size row "a-1" links to a `_ce.yaml` config.
- No paper here studies hard negatives for UI or DOM element ranking; that is covered by other researchers.

---

## Q2. What is the standard way to scale cross-encoder ranking to many candidates (retrieve-then-rerank), and what speed/accuracy trade-off is reported?

### Takeaway
The standard pattern is a cheap first stage (BM25 or a bi-encoder with precomputable embeddings) that retrieves top-K, followed by a cross-encoder rerank of only those K. Cross-encoders are more accurate: about 3 Spearman points on STSb and 6-7 points cross-topic in SBERT, and 0.742 vs 0.648 NDCG@10 for the BERT reranker vs ANCE on TREC DL. They are also orders of magnitude slower: 65 hours vs 5 seconds for 10k-sentence pair search, and 1.15 s vs 11.6 ms per query. Most of the reranking gain comes from the top part of the candidate list: about one fifth of the inferences gives more than half of monoBERT's gain. Small distilled cross-encoders such as MiniLM-L6 keep nearly all of the accuracy at roughly 2x the speed of L12.

### Cited Findings

#### Passage Re-ranking with BERT (monoBERT): Nogueira and Cho, arXiv 1901.04085, 2019
- **Method:** the query is BERT sentence A, truncated to 64 tokens, and the passage is sentence B, with the total capped at 512 tokens. The [CLS] vector goes to a single-layer classifier that outputs P(relevant). Passages are scored independently (pointwise binary cross-entropy) and BM25's top-1,000 are reranked. Training negatives come from the BM25 top-1,000. Training used 100k iterations at batch 128 (12.8M pairs, under 2% of the training set), about 30 h on a TPU v3-8, with Adam lr 3e-6, 10k warmup and dropout 0.1. — [arXiv 1901.04085](https://ar5iv.labs.arxiv.org/html/1901.04085)
- **Results** (MS MARCO passage MRR@10, dev / eval) — [monoBERT](https://ar5iv.labs.arxiv.org/html/1901.04085):
  - BM25 (Lucene, untuned): 16.7 / 16.5
  - IRNet (previous SOTA): 27.8 / 28.1
  - BERT-Base: 34.7 dev
  - BERT-Large: 36.5 / 35.8
  - TREC-CAR MAP: BERT-Large 33.5 vs BM25 tuned 15.3
  - The paper claims a 27% relative MRR@10 gain over the previous SOTA. The ar5iv table was flattened, so column alignment was inferred by the fetch tool.
- No latency reported. — [monoBERT](https://ar5iv.labs.arxiv.org/html/1901.04085)

#### Multi-Stage Document Ranking with BERT (monoBERT to duoBERT): Nogueira, Yang, Cho, Lin, arXiv 1910.14424
- **Pipeline:** BM25 retrieves k0 = 1000, monoBERT (pointwise) keeps the top k1 = 50, and duoBERT (pairwise over candidate pairs) produces the final order. — [arXiv 1910.14424](https://ar5iv.labs.arxiv.org/html/1910.14424)
- **MS MARCO dev MRR@10:** Anserini BM25 18.7, + monoBERT 37.2, + duoBERT 38.2 (Sum) / 38.3 (Binary), + TCP 39.0. — [1910.14424](https://ar5iv.labs.arxiv.org/html/1910.14424)
- **Cost model:** cost is counted in BERT inferences. monoBERT costs k0 per query; duoBERT costs k1(k1-1), which is 2,450 for k1 = 50. The suggested k1 = 20 adds 380 inferences, about +40%. Compared with k0 = 1000, "about a fifth of the inferences already yields more than half the gain" (figure-only, no table). — [1910.14424](https://ar5iv.labs.arxiv.org/html/1910.14424)
- Note: the BM25 baseline differs between the two Nogueira papers (16.7 Lucene untuned vs 18.7 Anserini) because the implementations differ.

#### Sentence-BERT: Reimers and Gurevych, EMNLP-IJCNLP 2019, arXiv 1908.10084
- **Proposal:** a siamese, tied-weight BERT with pooling (MEAN by default) that produces sentence embeddings compared by cosine. Training objectives: classification on (u, v, |u-v|) with softmax cross-entropy on NLI, cosine-MSE regression, or a triplet loss with margin 1. — [arXiv 1908.10084](https://ar5iv.labs.arxiv.org/html/1908.10084)
- **Cost argument:** finding the most similar pair in 10,000 sentences with a BERT cross-encoder needs about 50 million inferences (about 65 hours). SBERT needs about 5 s to embed plus about 0.01 s of cosine computation. — [SBERT](https://ar5iv.labs.arxiv.org/html/1908.10084)
- **Accuracy cost of the bi-encoder** (STSb test Spearman, BERT cross-encoder vs SBERT) — [SBERT](https://ar5iv.labs.arxiv.org/html/1908.10084):
  - NLI + STSb training, base: 88.33 vs 85.35
  - NLI + STSb training, large: 88.77 vs 86.10
  - STSb only, base: 84.30 vs 84.67 (about equal)
  - Argument Facet Similarity, cross-topic: BERT-base 57.23 vs SBERT-base 50.65, and BERT-large 60.34 vs SBERT-large 53.10. The bi-encoder generalizes worse to unseen topics.
- **Pooling ablation** (STSb dev): MEAN 87.44, CLS 86.62, MAX 69.92 (STSb-trained). — [SBERT](https://ar5iv.labs.arxiv.org/html/1908.10084)
- **Throughput:** SBERT-base runs at 44 sentences/s on CPU (83 with smart batching) and 1378 on GPU (2042 with smart batching). — [SBERT](https://ar5iv.labs.arxiv.org/html/1908.10084)

#### Dense retrieval speed vs BERT reranking (from DPR and ANCE)
- **ANCE online latency:** BM25 retrieval 37 ms, BERT rerank 1.15 s, BM25 + BERT total 1.42 s, ANCE dense retrieval 11.6 ms. The paper says dense retrieval "provides a 100x speed up compared to BERT Rerank." — [ANCE](https://ar5iv.labs.arxiv.org/html/2007.00808)
- **Accuracy gap that remains:** TREC DL passage NDCG@10 is 0.742 for the BERT reranker vs 0.648 for ANCE retrieval. — [ANCE](https://ar5iv.labs.arxiv.org/html/2007.00808)
- **DPR:** 995 questions/s (top-100 passages each) with a FAISS in-memory index, vs 23.7 questions/s per CPU thread for BM25/Lucene. — [DPR](https://ar5iv.labs.arxiv.org/html/2004.04906)

#### MiniLM: Wang et al., NeurIPS 2020, arXiv 2002.10957
- **Proposal:** "deep self-attention distillation." The student mimics only the teacher's last Transformer layer, through (1) the attention distributions (query-key scaled dot-product) and (2) the value relation (value-value scaled dot-product), both with KL-divergence losses. Distilling one layer removes the layer-mapping search. Because value relations are relation matrices, student and teacher hidden sizes can differ without projection parameters. For small students, a "teacher assistant" of intermediate size is distilled first. The teacher is uncased BERT-Base (about 109M). — [arXiv 2002.10957](https://ar5iv.labs.arxiv.org/html/2002.10957)
- **Results** (dev sets, SQuAD 2.0 F1 / MNLI-m acc) — [MiniLM](https://ar5iv.labs.arxiv.org/html/2002.10957):
  - 6x768 (66M): MiniLM 76.4 / 84.0 vs BERT-Base 76.8 / 84.5, DistilBERT 70.7 / 79.0, TinyBERT 73.1 / 83.5. It is 2.0x faster than BERT-Base (46.9 s vs 93.1 s).
  - 6x384 (22M, the size class of DOMPilot's encoder): MiniLM 72.4 / 82.2, with teacher assistant 72.7 / 82.4, vs TinyBERT 71.6 / 81.4
  - 4x384 (19M): 69.4 / 80.3
  - 12x384 distilled from a stronger in-house teacher (33M): 81.7 / 85.7 at 2.7x speedup over BERT-Base

#### sentence-transformers MS MARCO MiniLM cross-encoders (sbert.net and HF model card)
- **Results** (TREC DL19 NDCG@10 / MS MARCO dev MRR@10 / docs per second) — [sbert.net pretrained cross-encoders](https://www.sbert.net/docs/cross_encoder/pretrained_models.html):
  - ms-marco-TinyBERT-L2-v2: 69.84 / 32.56 / 9000
  - ms-marco-MiniLM-L2-v2: 71.01 / 34.85 / 4100
  - ms-marco-MiniLM-L4-v2: 73.04 / 37.70 / 2500
  - **ms-marco-MiniLM-L6-v2: 74.30 / 39.01 / 1800**
  - ms-marco-MiniLM-L12-v2: 74.31 / 39.02 / 960
  - ms-marco-electra-base: 71.99 / 36.41 / 340
- **Model card details:** 22.7M params; "Runtime was computed on a V100 GPU"; a fine-tune of microsoft/MiniLM-L12-H384-uncased trained on MS MARCO passage ranking. Recommended usage is to retrieve candidates (e.g. with ElasticSearch), then score each (query, passage) pair and sort. — [HF model card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2)
- Raw scores are logits ("can reasonably range between -10 and 10"), and a Sigmoid activation gives 0-1 values. — [sbert.net](https://www.sbert.net/docs/cross_encoder/pretrained_models.html)

#### ModernBERT: Warner et al., arXiv 2412.13663, Dec 2024
- **Architecture:** no bias terms, pre-norm, RoPE, GeGLU, and alternating attention (every third layer global with RoPE theta 160k; the rest use a 128-token local window). It uses unpadding with Flash Attention variable-length kernels (FA3 for global layers, FA2 for local), plus torch.compile (+10% throughput). The tokenizer is a modified OLMo BPE with 50,368 tokens. Context is 8,192 tokens, trained on 2T tokens including code. — [arXiv 2412.13663](https://arxiv.org/html/2412.13663)
- **Sizes:** base has 149M params, 22 layers and hidden size 768; large has 395M params, 28 layers and hidden size 1024. — [ModernBERT](https://arxiv.org/html/2412.13663)
- **Results (base / large):**
  - GLUE: 88.4 / 90.4
  - BEIR nDCG@10, single-vector: 41.6 / 44.0
  - BEIR nDCG@10, ColBERT: 51.3 / 52.4
  - CodeSearchNet: 56.4 / 59.5
  - StackOverflow-QA: 73.6 / 83.9
  - The paper calls it the first MLM-trained model to beat DeBERTaV3-base on GLUE.
  - [ModernBERT](https://arxiv.org/html/2412.13663)
- **Speed** (RTX 4090, thousands of tokens/s; short-fixed 512 / long-fixed 8192 / long-variable) — [ModernBERT Table 2](https://arxiv.org/html/2412.13663):
  - ModernBERT-base: 148.1 / 123.7 / 133.8
  - BERT-base: 180.4 / – / –
  - DeBERTaV3-base: 70.2 / – / –
  - NomicBERT-base: 117.1 / 46.1 / 23.1
  - GTE-en-MLM-base: 123.7 / 46.8 / 23.4
  - ModernBERT-large: 52.3 / 46.8 / 49.8
  - Base handles a max batch of 1,604 at short context.
- **Note:** at short fixed length, original BERT-base is still faster than ModernBERT-base (180.4 vs 148.1 K tok/s). ModernBERT's speed advantage is in long and variable-length inputs. — [ModernBERT](https://arxiv.org/html/2412.13663)

### Inferences
- **DOMPilot latency math:** about 7-13 ms per element on CPU, so a 2,500-element page would take roughly 20-30 s if latency stays linear. That is far too slow; a two-stage design is the standard fix.
  - **Stage 1** shortlists the top K = 30-50 elements. Options, cheapest first: BM25/lexical match of instruction vs element text; a small bi-encoder (e.g. a MiniLM sentence-transformer) that embeds each element line once per page snapshot and reuses the embeddings across steps on the same page; or a tiny cross-encoder such as MiniLM-L2 (about 2.3x the docs/s of L6 per the sbert table).
  - **Stage 2** runs the existing MiniLM-L6 cross-encoder on only those K, which caps cost at about K x 10 ms, around 0.3-0.5 s.
  - Stage-1 recall@K must be measured, because a target missed in stage 1 is unrecoverable. The cited DPR, ANCE and RocketQA papers all report Recall@K alongside MRR for this reason.
- **Borrow (Nogueira et al. 1910.14424):** plot target accuracy vs K (rerank depth). Most of the gain arrives early, so K can likely be small (tens, not hundreds), which suits CPU inference.
- **Borrow (SBERT):** a bi-encoder alone will be less accurate and generalize worse to unseen sites (about 6-7 Spearman points cross-topic), so use it only for recall, not the final decision.
- **Keep MiniLM-L6:** L6 matches L12 (39.01 vs 39.02 MRR@10) at about 1.9x the speed, while L4 loses 1.3 points for 1.4x the speed. L6 is the sweet spot of that family for DOMPilot's CPU budget.
- **ModernBERT-base** (149M) is about 6.5x DOMPilot's parameter count and gives no speed advantage at short (<= 512) sequence lengths vs BERT-base. It is therefore unlikely to be faster than MiniLM-L6 on CPU at max_len 192. Its 8,192 context matters for a different design: putting the instruction plus many element lines in one sequence and scoring all elements in a single pass, as opposed to one pass per pair. That is a plausible reason a decision model (e.g. Laya) builds on it. This is inference; I did not verify Laya's architecture.

### Gaps
- No CPU latency numbers were found for the MiniLM cross-encoders. The sbert docs/s figures are V100 GPU only.
- The hardware for sbert.net's docs/s table is not stated on that page, only on the HF card (V100).
- The 1910.14424 k0-vs-MRR curve exists only as a figure, so there are no exact values for k0 = 50/100/200.
- The exact training recipe of ms-marco-MiniLM-L6-v2 (loss, negatives, any knowledge distillation from larger cross-encoders) is not documented on the model card or the visible sbert.net MS MARCO training page. My recollection that the v2 models were trained with knowledge distillation from a cross-encoder ensemble is UNVERIFIED.
- The model card lists the base as MiniLM-L12-H384-uncased. How the 6-layer version was derived (e.g. layer dropping) is UNVERIFIED.
- ModernBERT's conference venue is not confirmed; Semantic Scholar lists arXiv only.

---

## Q3. Which loss works best for cross-encoder rerankers: pointwise BCE or listwise softmax with negatives? (Plus head design: BERT pair classification and span heads.)

### Takeaway
Listwise softmax cross-entropy over 1 positive + n negatives (LCE) beats pointwise BCE consistently, but modestly: about +1 to +3.6 MRR points on MS MARCO and +2.2 NDCG points zero-shot on BEIR. The gain grows with group size, and RankT5 needs about 20-30 documents per list before softmax beats pointwise. DOMPilot's 41-item listwise softmax is already the recommended design. Its biggest remaining lever is which negatives fill the list (Q1), not the loss.

### Cited Findings

#### BERT: Devlin et al., NAACL 2019, arXiv 1810.04805
- **Pair classification:** "Sentence pairs are packed together into a single sequence" as [CLS] A [SEP] B [SEP], with learned segment (A/B) embeddings. The final [CLS] hidden state C feeds the only new parameters, W in R^{K x H}, trained with log-softmax classification loss. — [arXiv 1810.04805](https://ar5iv.labs.arxiv.org/html/1810.04805)
- **SQuAD v1.1 span head:** only a start vector S and end vector E are added. P(start = i) is a softmax over S·T_i, and the end is handled the same way with E. A span's score is S·T_i + E·T_j, and prediction takes the max-scoring span with j >= i. Training maximizes the log-likelihood of the correct start and end. — [BERT](https://ar5iv.labs.arxiv.org/html/1810.04805)
- **SQuAD v2.0 no-answer:** the null answer is a span at [CLS]. Predict non-null only when the best span's score exceeds the null score plus a threshold tau, with tau tuned on dev for F1. — [BERT](https://ar5iv.labs.arxiv.org/html/1810.04805)
- **Headline numbers:**
  - GLUE 80.5 (+7.7 absolute) and MultiNLI 86.7
  - SQuAD v1.1 test F1 93.2 / EM 87.4 (ensemble + TriviaQA)
  - SQuAD v2.0 test F1 83.1 / EM 80.0
  - BERT-Base: 12 layers, 768 hidden, 110M params. BERT-Large: 24 layers, 1024 hidden, 340M params.
  - [BERT](https://ar5iv.labs.arxiv.org/html/1810.04805)

#### monoBERT and duoBERT losses
- monoBERT is pointwise BCE: -log s for relevant, -log(1-s) for non-relevant. duoBERT is pairwise cross-entropy on whether i is more relevant than j. — [1910.14424](https://ar5iv.labs.arxiv.org/html/1910.14424), [1901.04085](https://ar5iv.labs.arxiv.org/html/1901.04085)

#### LCE vs pointwise ("Vanilla"): Gao et al., ECIR 2021
- MS MARCO document dev MRR@100, Vanilla to LCE — [arXiv 2101.08751](https://ar5iv.labs.arxiv.org/html/2101.08751):
  - Indri: 38.34 to 39.55
  - BM25: 36.97 to 39.66
  - BM25* (tuned): 39.28 to 42.23
  - HDCT: 40.84 to 43.38
- All gains are significant (t-test p < 0.05) and grow as the retriever gets stronger. HDCT + LCE (ensemble) ranked first on the MS MARCO document leaderboard at 40.5 MRR@100. — [LCE](https://ar5iv.labs.arxiv.org/html/2101.08751)
- **Group size:** size 2 (1 positive + 1 negative) is "much worse" than 4, and larger groups give further gains (figure only). — [LCE](https://ar5iv.labs.arxiv.org/html/2101.08751)
- Not reported: MS MARCO passage numbers or MRR@10.

#### Replication with ELECTRA-Base: Pradeep et al., ECIR 2022 (numbers from the repo README)
- Pointwise CE 0.365 vs LCE with 7 negatives 0.401 MRR@10 (TCT-ColBERTv2 negatives and first stage). With BM25 the scores are 0.378 vs 0.391. — [replicate-lce](https://github.com/castorini/replicate-lce)
- **LCE group size** (TCT / BM25 MRR@10) — [replicate-lce](https://github.com/castorini/replicate-lce):
  - 2: 0.393 / 0.381
  - 4: 0.400 / 0.397
  - 8: 0.401 / 0.402
  - 16: 0.408 / 0.403
  - 32: 0.414 / 0.407
  - The gain is monotonic up to 32.

#### RankT5: Zhuang et al., SIGIR 2023, arXiv 2210.10634
- **Losses compared** on T5 rankers: pointwise sigmoid CE (PointCE), pairwise logistic, listwise softmax CE, and Poly-1. Each training list is 1 positive + (m-1) negatives sampled uniformly from a dual-encoder retriever's top-1000, with m up to 36. — [arXiv 2210.10634](https://ar5iv.labs.arxiv.org/html/2210.10634)
- **MS MARCO dev MRR@10, encoder-only RankT5:** PointCE 0.4216, Pair 0.4206, Softmax 0.4305, Poly1 0.4296. The monoT5 baseline is 0.4156. — [RankT5](https://ar5iv.labs.arxiv.org/html/2210.10634)
- **NQ NDCG@10, encoder-only:** PointCE 0.6099, Pair 0.6215, Softmax 0.6231, Poly1 0.6279. — [RankT5](https://ar5iv.labs.arxiv.org/html/2210.10634)
- **Zero-shot BEIR** (15 sets, trained on MS MARCO): PointCE 0.5024 vs Softmax 0.5241 average NDCG@10. Softmax wins on 11 of 15, significant at p <= 0.05. Listwise also transfers better out of domain. — [RankT5](https://ar5iv.labs.arxiv.org/html/2210.10634)
- **List size:** performance rises with m in {5, 10, 20, 30, 36}. Softmax needs about 20-30 documents per list to beat PointCE, and NQ saturates above about 30 (figures only). — [RankT5](https://ar5iv.labs.arxiv.org/html/2210.10634)

#### Practitioner view (sentence-transformers docs)
- sbert.net now ships cross-encoder losses: BinaryCrossEntropyLoss, CachedMultipleNegativesRankingLoss, ListNet, ListMLE, PListMLE, RankNet and LambdaLoss, plus a `mine_hard_negatives()` utility. The docs say only "anecdotally" that LambdaLoss and BinaryCrossEntropyLoss are "quite strong", with no comparative numbers. — [sbert.net MS MARCO cross-encoder training](https://sbert.net/examples/cross_encoder/training/ms_marco/README.html)

### Inferences
- DOMPilot's listwise softmax over 41 candidates sits above the roughly 20-30 list size where RankT5 found softmax starts beating pointwise, and in the range where the replication saw monotonic gains (up to 32). Keep it. Switching to BCE would likely lose accuracy and out-of-domain (unseen website) robustness, based on RankT5's BEIR result.
- **Borrow (RankT5, optional):** Poly-1 is a one-line change: softmax CE + epsilon x (1 - p_target), with epsilon = 1. It gave small, inconsistent extra gains, so try it only if time allows.
- **Borrow (BERT SQuAD v2):** for the value head, use the [CLS] position as a "null span" for CLICK/SELECT steps with no typed value, and tune a threshold tau on a dev split instead of always forcing a span. At decode time, take the max of start_i + end_j with j >= i. Also mask out element-segment tokens so spans can only come from the instruction (segment A). The masking is inference; BERT's paper does not discuss segment masking.
- **Borrow (Nogueira and Cho):** the max_len 192 budget can mirror monoBERT's query/passage truncation. Cap the instruction tokens (they used 64 for the query) so long element lines do not push out the instruction. Truncate element text, not the instruction.
- The final score p(target) x p(op) is outside these papers' scope; calibration is covered by other researchers.

### Gaps
- I found no published comparison of losses on a 22M MiniLM cross-encoder specifically. The evidence comes from BERT-Base/Large (LCE), ELECTRA-Base (replication) and T5 (RankT5).
- The LCE paper's passage-level and MRR@10 results were not in the fetched content. Its main numbers are MS MARCO document MRR@100.
- sbert.net gives no numeric loss comparison. Its LambdaLoss/BCE ranking is anecdotal.
- No source here covers joint multi-task training (ranking + op classification + span) with a shared encoder, or how to weight those losses. DOMPilot would need its own ablation.
