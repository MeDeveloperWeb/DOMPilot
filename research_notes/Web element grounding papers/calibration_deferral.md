# Calibration and selective prediction (abstain / defer) for fine-tuned encoders, agents and small-to-large routing

Scope: papers on calibration and selective prediction, and how they apply to DOMPilot's confidence `c = p(target) x p(op)` and its "defer to planner LLM / ask user" rule. Out of scope (other researchers cover it): web-agent grounding methods, HTML models, cross-encoder ranking.

Verification method: metadata (title, authors, date, arXiv comment / venue) was pulled from the arXiv API for every arXiv ID below. Numbers were read from the full-text PDFs (converted with pdftotext), not from search snippets, unless marked otherwise. "[unverified]" marks claims I could not confirm from a primary source in this session.

---

## Q1. How miscalibrated are fine-tuned transformer encoders, and how much does temperature scaling fix it?

### Takeaway
Fine-tuned BERT/RoBERTa classifiers are only mildly miscalibrated in-domain (ECE about 1.8-2.7%), and temperature scaling (one scalar T fitted on a validation set) brings this to about 0.8-1.1%. Out-of-domain they are much worse (ECE 3.6-12.6%), and temperature fitted in-domain barely helps there. ECE itself is a noisy, bin-dependent estimate, so report it with a fixed protocol plus a second binning scheme and a proper scoring rule (NLL or Brier).

### Cited Findings

#### Guo, Pleiss, Sun, Weinberger. "On Calibration of Modern Neural Networks." ICML 2017. arXiv 1706.04599
- **What it proposed.** It showed that modern deep nets (deeper and wider, with batch norm and less weight decay) are overconfident even though they are more accurate. It introduced ECE/MCE plus reliability diagrams as the standard tools, and found temperature scaling to be the best post-hoc fix among the methods it compared. — [arXiv 1706.04599](https://arxiv.org/abs/1706.04599)
- **ECE definition.** Predictions are grouped into M equal-width interval bins, each of size 1/M. `ECE = sum_m (|B_m| / n) * |acc(B_m) - conf(B_m)|`, where acc is the fraction correct in bin m and conf is the mean top-label confidence in bin m. `MCE = max_m |acc(B_m) - conf(B_m)|`. Table 1 uses **M = 15** bins. — [arXiv 1706.04599](https://arxiv.org/abs/1706.04599)
- **Temperature scaling.** `q_i = max_k softmax(z_i / T)_k`. T > 1 softens and T -> infinity tends to 1/K. A single T is "optimized with respect to NLL on the validation set". Because T "does not change the maximum of the softmax function... temperature scaling does not affect the model's accuracy." — [arXiv 1706.04599](https://arxiv.org/abs/1706.04599)
- **Mechanism.** Miscalibration shows up as NLL overfitting while 0/1 error keeps improving. For example, on CIFAR-100 (ResNet-110 with stochastic depth), test error drops from 29% to 27% in the region where NLL overfits. — [arXiv 1706.04599](https://arxiv.org/abs/1706.04599)
- **Headline numbers (ECE %, M = 15, Table 1, uncalibrated -> temperature scaling):**
  - CIFAR-100 ResNet-110: 16.53 -> 1.26
  - CIFAR-100 Wide ResNet-32: 15.0 -> 2.32
  - CIFAR-10 ResNet-110: 4.6 -> 0.83
  - ImageNet ResNet-152: 5.48 -> 1.86
  - Birds ResNet-50: 9.19 -> 1.85
  - NLP rows: 20 Newsgroups DAN-3: 8.02 -> 4.11; SST Binary TreeLSTM: 6.63 -> 1.84; SST Fine-grained TreeLSTM: 6.71 -> 2.56; Reuters DAN-3: 0.85 -> 0.91 (TS slightly worse when the model is already calibrated)
  - Matrix scaling (K x K params) overfits badly, e.g. CIFAR-100 ResNet-110 reaches 25.49
  
  — [arXiv 1706.04599](https://arxiv.org/abs/1706.04599)
- **DOMPilot should borrow:** the exact ECE formula with M = 15, the reliability diagram, and 1-parameter temperature scaling fitted by NLL on held-out data. Do not use vector or matrix scaling with only a few thousand calibration examples.

#### Desai and Durrett. "Calibration of Pre-trained Transformers." EMNLP 2020. arXiv 2003.07892
- **What it studied.** Calibration of BERT and RoBERTa (fine-tuned encoders, the closest analogue to DOMPilot's MiniLM cross-encoder) against non-pretrained baselines (DA, ESIM) on three tasks, each with an in-domain (ID) and out-of-domain (OD) test set: SNLI -> MNLI, QQP -> TwitterPPDB, SWAG -> HellaSWAG. ECE uses **k = 10** equal-width bins and is averaged over 5 runs. — [arXiv 2003.07892](https://arxiv.org/abs/2003.07892)
- **Abstract claims.** Pre-trained models are calibrated in-domain out of the box. Compared with baselines, their out-of-domain calibration error is up to 3.5x lower. Temperature scaling further reduces in-domain error, and label smoothing helps out-of-domain. — [arXiv 2003.07892](https://arxiv.org/abs/2003.07892)
- **Headline numbers (ECE %, MLE-trained, Table 3, out-of-the-box -> temperature-scaled):**

  | Model | SNLI (ID) | QQP (ID) | SWAG (ID) | MNLI (OD) | TwitterPPDB (OD) | HellaSWAG (OD) |
  |---|---|---|---|---|---|---|
  | BERT | 2.54 -> 1.14 | 2.71 -> 0.97 | 2.49 -> 0.85 | 7.03 -> 3.61 | 8.51 -> 7.15 | 12.62 -> 12.83 |
  | RoBERTa | 1.93 -> 0.84 | 2.33 -> 0.88 | 1.76 -> 0.76 | 3.62 -> 1.46 | 9.55 -> 7.86 | 11.93 -> 11.22 |

  — [arXiv 2003.07892](https://arxiv.org/abs/2003.07892)
- **Learned temperatures (Table 4).** They stay close to 1 in-domain (BERT 1.20 / 1.34 / 0.99, RoBERTa 1.16 / 1.39 / 1.10) and grow under stronger shift (TwitterPPDB 2.91 / 2.79, HellaSWAG 3.61 / 2.77). The authors suggest that "the degree of distribution shift and magnitude of T may be closely related." — [arXiv 2003.07892](https://arxiv.org/abs/2003.07892)
- **Label smoothing.** Label smoothing (alpha = 0.1) hurts in-domain ECE (e.g., RoBERTa SNLI 6.38 vs 1.93 for MLE) but helps strongly out of domain. On HellaSWAG, RoBERTa-LS reaches 2.14 vs 11.93 for MLE, which the paper describes as "a factor of 5.8 less ECE". Temperature scaling on top of LS often makes things worse. — [arXiv 2003.07892](https://arxiv.org/abs/2003.07892)
- **DOMPilot should borrow:** expect small in-domain ECE (about 2%) and a TS fix to about 1%, but large ECE on unseen websites. Keep a separate "unseen-site" test split and report ECE there too. If OOD calibration matters more than ID, try label smoothing 0.1 as a training option.

#### Nixon, Dusenberry, Jerfel, Nguyen, Liu, Zhang, Tran. "Measuring Calibration in Deep Learning." arXiv 1904.01685 (2019)
- **Critique of ECE.** It studies the design choices in calibration metrics: top-label only vs all classes, thresholding, class-conditioning, number of bins, adaptive (equal-mass) vs fixed bins, and L1 vs L2 norm. Across MNIST, Fashion-MNIST, CIFAR-10/100 and ImageNet, "conclusions on the rank ordering of recalibration methods is drastically impacted by the choice of calibration measure." — [arXiv 1904.01685](https://arxiv.org/abs/1904.01685)
- **Bin-count trade-off.** "Selecting the number of bins has a bias-variance tradeoff." More bins give lower bias but higher variance as bins become sparse. Because networks are sharp (most predictions near 1.0), only a few bins carry most of the ECE. — [arXiv 1904.01685](https://arxiv.org/abs/1904.01685)
- **Proposals and recommendations.** It proposes SCE (static calibration error over all classes) and ACE (adaptive calibration error, equal-mass ranges), and recommends class-conditioning, adaptive binning and the L2 norm. "Adaptive binning schemes lead to more stablity of metric rank ordering when the number of bins vary." — [arXiv 1904.01685](https://arxiv.org/abs/1904.01685)
- **Proper scoring rules.** NLL and Brier score do not directly measure calibration. The Brier score decomposes into components that include calibration error, and models trained on a proper scoring rule "often yield uncalibrated probabilities." — [arXiv 1904.01685](https://arxiv.org/abs/1904.01685)
- **Venue [unverified].** I believe it appeared at a CVPR 2019 workshop. The arXiv entry has no venue comment.
- **DOMPilot should borrow:** report ECE at 15 equal-width bins (for comparability with Guo) and also with equal-mass bins (ACE-style), plus Brier and NLL. Show the bin counts on the reliability diagram.

#### Kumar, Liang, Ma. "Verified Uncertainty Calibration." arXiv 1909.10155 (NeurIPS 2019 [venue unverified])
- **Scaling methods are less calibrated than they look.** Popular scaling methods (Platt, temperature scaling) are "less calibrated than reported", and current techniques cannot estimate how miscalibrated they are. The authors also note that histogram binning is sample-inefficient. — [arXiv 1909.10155](https://arxiv.org/abs/1909.10155)
- **Proposals.** It proposes the scaling-binning calibrator (fit a scaling function, then bin its outputs) and a debiased ECE estimator, reporting "35% lower calibration error than histogram binning" in multiclass experiments. Code is the `uncertainty-calibration` PyPI package. — [arXiv 1909.10155](https://arxiv.org/abs/1909.10155)
- **DOMPilot should borrow:** treat a small plug-in ECE after temperature scaling as an optimistic estimate, especially with few calibration examples.

#### Roelofs, Cain, Shlens, Mozer. "Mitigating Bias in Calibration Error Estimation." arXiv 2012.08668 (AISTATS 2022 [venue unverified])
- **Findings.** Binned ECE estimators are biased. "Estimators with bins of equal mass (number of instances) have lower bias than estimators with bins of equal width." It proposes ECE_sweep, which uses equal-mass bins and chooses the largest bin count that keeps the calibration curve monotonic. — [arXiv 2012.08668](https://arxiv.org/abs/2012.08668)
- **DOMPilot should borrow:** an equal-mass-bin ECE as the robustness check next to the 15-bin equal-width ECE.

#### Brier score / proper scoring rules (short note)
- The Brier score (Brier, 1950) is the mean squared difference between a predicted probability and the actual 0/1 outcome. It is a proper scoring rule (Gneiting and Raftery, 2007) whose decomposition includes a calibration term. — [Nixon et al., arXiv 1904.01685](https://arxiv.org/abs/1904.01685)
- A 2026 tool-use-agent paper uses a weighted Brier-score reward in RL to train calibrated verbalized confidence, which shows Brier is also used as a training signal, not just as a metric. — [Xuan et al., arXiv 2601.07264](https://arxiv.org/abs/2601.07264)

### Inferences
- MiniLM-L6 is a distilled 22.7M-param encoder, and no paper I found reports its calibration. The closest evidence is BERT/RoBERTa (Desai and Durrett). The prior expectation is mild in-domain overconfidence (ECE of a few %) that TS fixes, and much larger ECE on unseen websites. This is an extrapolation, so DOMPilot must measure it.
- **Product confidence is not covered by any of these papers.** `c = p(target) x p(op)` is a calibrated probability of "both correct" only if (a) each head is calibrated and (b) target-correctness and op-correctness are conditionally independent given the confidence. Both heads share one encoder, so their errors are likely correlated (a page the model misreads tends to break both). Calibrating each head separately therefore does not guarantee that the product is calibrated. Measure ECE on the **joint** event `correct = (target right) AND (op right)` (AND value right, if the value is executed), and fit the final recalibration on that joint event.
- A target softmax over a **variable** number of candidates (about 41 on average) behaves differently on pages with 10 vs 200 candidates. Check the reliability diagram stratified by candidate count. If it differs, a single T is not enough; consider a small calibrator with candidate count as a feature (Kamath-style, see Q2).
- The learned T is itself a cheap shift detector: Desai's in-domain T was about 1.1-1.4 and the OOD-fitted T was about 2.8-3.6. If T fitted on unseen-site data is much larger than T fitted on seen-site data, the model is overconfident on new sites.

### Gaps
- No published calibration numbers for MiniLM / small cross-encoders as classifiers, and none for a softmax over a variable-size candidate list (DOM elements).
- No paper found that specifically analyzes calibration of a product of two classifier heads. The product-calibration pitfall above is my inference from probability basics, not a cited result.
- Nixon et al. and Roelofs et al. are cited from their arXiv versions; venue labels are from memory, not re-checked.

---

## Q2. What is the standard way to evaluate and choose an abstention / deferral threshold?

### Takeaway
The standard tool is the **risk-coverage curve**: sort examples by confidence, answer the top fraction (coverage), and measure the error rate on what is answered (selective risk). Summary metrics are AURC (area under that curve, lower is better) and "coverage at a target accuracy/risk". Pick the threshold on a held-out calibration set as the lowest confidence that keeps selective risk at or below the target, ideally using a high-probability upper bound (Geifman and El-Yaniv's SGR, or conformal / Learn-Then-Test as in KnowNo and SafeGround). Calibration and selective prediction are different properties: temperature scaling makes the number interpretable but barely changes the ranking that drives the risk-coverage curve.

### Cited Findings

#### Geifman and El-Yaniv. "Selective Classification for Deep Neural Networks." arXiv 1705.08500 (NIPS 2017 [venue from common citation; arXiv entry has no venue comment])
- **Definitions.** A selective classifier is (f, g), where g(x) in {0, 1} decides whether to predict. Coverage `phi(f,g) = E[g(x)]` is the probability mass that is not rejected. Selective risk = the error rate on covered examples. "The risk of a selective classifier can be traded-off for coverage." — [arXiv 1705.08500](https://arxiv.org/abs/1705.08500)
- **Confidence functions.** It uses softmax response (SR, the max softmax probability) and MC-dropout. On CIFAR the two have "nearly identical" risk-coverage curves. On ImageNet, SR is significantly better; for example, top-1 at 60% coverage gives SR 10% error, while MC-dropout is higher (exact figure cut off in my extract). — [arXiv 1705.08500](https://arxiv.org/abs/1705.08500)
- **SGR algorithm (Selection with Guaranteed Risk).** Inputs are a classifier, a confidence function, a confidence level delta, a target risk r* and a labeled set S_m. It sorts S_m by confidence and binary-searches for the threshold whose numerical generalization bound on selective risk (a tight binomial-tail bound) is at most r* with probability 1 - delta. — [arXiv 1705.08500](https://arxiv.org/abs/1705.08500)
- **Headline numbers:**
  - CIFAR-10 (VGG-16, 93.54% validation accuracy): SGR fitted on about 5,000 validation images, tested on the other about 5,000, with delta = 0.001. The test risk was always below the bound, and "1% error while covering more than 78% of the domain".
  - ImageNet: "2% error in top-5 ImageNet classification can be guaranteed with probability 99.9%, and almost 60%" coverage.
  
  — [arXiv 1705.08500](https://arxiv.org/abs/1705.08500)
- **DOMPilot should borrow:** the definitions (coverage, selective risk), the simple max-probability confidence as the baseline, and the idea of choosing the threshold with an upper confidence bound on risk instead of the raw point estimate.

#### Kamath, Jia, Liang. "Selective Question Answering under Domain Shift." ACL 2020. arXiv 2006.09462
- **Setting.** A BERT-base QA model trained on SQuAD 1.1 is tested on a 50/50 mix of SQuAD and an *unknown* OOD dataset. A small set of *known* OOD data (a different dataset) is available for calibration. Results are averaged over 20 known/unknown combinations of five OOD QA datasets (NewsQA, TriviaQA and others; the full list was not extracted). — [arXiv 2006.09462](https://arxiv.org/abs/2006.09462)
- **Finding.** MaxProb (max softmax) works in-domain, but "models are overconfident on out-of-domain inputs", so it abstains poorly under shift. — [arXiv 2006.09462](https://arxiv.org/abs/2006.09462)
- **Method.** A **random-forest calibrator** (scikit-learn) with **seven features**: passage length, predicted-answer length, and the top-5 softmax probabilities. It is trained to predict whether the QA model is correct, on held-out SQuAD plus known-OOD examples. The authors note it is fast to retrain when new OOD data arrives, compared with retraining the QA model. — [arXiv 2006.09462](https://arxiv.org/abs/2006.09462)
- **Metrics.** The risk-coverage curve, its AUC, and coverage at Acc = 80% / 90%. The paper also stresses that selective prediction depends on *relative* confidence (ranking), while calibration error depends on *absolute* values. — [arXiv 2006.09462](https://arxiv.org/abs/2006.09462)
- **Headline numbers (Table 1, no test-time dropout; AUC lower is better):**

  | Method | AUC | Coverage @ Acc 80% | Coverage @ Acc 90% |
  |---|---|---|---|
  | MaxProb (QA trained on SQuAD) | 20.54 | 48.23% | 21.07% |
  | Calibrator, source data only | 19.27 | 53.67% | 26.68% |
  | Calibrator, source + known OOD | 18.47 | 56.06% | 29.42% |
  | MaxProb (QA trained on SQuAD + known OOD) | 19.61 | 51.75% | 22.76% |
  | Best possible (oracle) | 9.64 | 74.92% | 66.59% |

  The column-to-row mapping was reconstructed from a misaligned PDF table. It is consistent with the text: 56.1% vs 48.2% coverage at 80% accuracy. — [arXiv 2006.09462](https://arxiv.org/abs/2006.09462)
- **DOMPilot should borrow:** (1) report coverage at a target accuracy (e.g., coverage @ 90% / 95% step accuracy), not just ECE. (2) If plain `p(target) x p(op)` ranks errors poorly, train a tiny calibrator. Use logistic regression or a random forest on features such as top-5 target probabilities, margin top1 - top2, p(op), number of candidates and page length, using calibration data from websites not seen in training.

#### Xin, Tang, Yu, Lin. "The Art of Abstention: Selective Prediction and Error Regularization for Natural Language Processing." ACL 2021 (long)
- **Findings.** A study of selective prediction for NLP across models and confidence estimators, with a proposed error-regularization trick that improves confidence estimation at little extra compute. "Recent pre-trained transformer models simultaneously improve both model accuracy and confidence estimation effectiveness." Metrics: AUC of the risk-coverage curve and RPP (reversed pair proportion). — [ACL Anthology 2021.acl-long.84](https://aclanthology.org/2021.acl-long.84/)
- **Calibration vs selective prediction.** Calibration adjusts the overall confidence level, while selective prediction depends on relative confidence. Temperature scaling "globally increases or decreases the model's confidence on all examples, but the ranking of all examples' confidence is unchanged." — [ACL Anthology 2021.acl-long.84](https://aclanthology.org/2021.acl-long.84/)
- **DOMPilot should borrow:** do not expect TS to improve the risk-coverage curve. TS makes the threshold number meaningful ("0.9 means about 90% right"); improving the ranking needs a better model or a calibrator with extra features.

#### Varshney, Mishra, Baral. "Investigating Selective Prediction Approaches Across Several Tasks in IID, OOD, and Adversarial Settings." Findings of ACL 2022
- **Findings.** The study covers 17 datasets (NLI, duplicate detection, QA) in IID, OOD and adversarial settings: "none of the existing approaches consistently and considerably outperforms MaxProb in all three settings". Monte-Carlo dropout is best on duplicate detection but "does not fare well on NLI datasets, especially in the OOD setting." — [ACL Anthology 2022.findings-acl.158](https://aclanthology.org/2022.findings-acl.158/)
- **DOMPilot should borrow:** MaxProb (here, the product confidence) is a strong baseline. Any fancier confidence must beat it on AURC on DOMPilot's own unseen-site split before being adopted.

#### Threshold selection with guarantees (conformal / Learn-Then-Test)
- KnowNo calibrates on a held-out set with conformal prediction. With a user-chosen level 1 - epsilon, the robot completes the task correctly in 1 - epsilon of scenarios by asking for help when the prediction set has more than one option. — [Ren et al., arXiv 2307.01928](https://arxiv.org/abs/2307.01928)
- SafeGround uses Learn Then Test (LTT), a post-hoc calibration method based on data splitting. It derives a test-time uncertainty threshold with statistically guaranteed false discovery rate (FDR) control at a user-specified risk level alpha. — [Wang, Fan, Wang, arXiv 2602.02419](https://arxiv.org/abs/2602.02419)

### Inferences

#### Recipe for DOMPilot (beginner-friendly; standard practice assembled from the papers above)

**0. Splits.** Use train / calibration (validation) / test, with at least 1,000 steps in each of calibration and test if possible. Split **by website**, not by step, so that pages from one site never appear in two splits. Also keep an "unseen websites" test split, because Desai and Durrett and Kamath et al. both show calibration breaks under shift.

**1. Log per step:** the target-head logits (variable length), the op-head logits, the predicted and gold target index, the predicted and gold op, and the number of candidates. Then:
`c = p_target_max * p_op_max` and `correct = (pred_target == gold_target) and (pred_op == gold_op)`. Add `and value_ok` if the value span is executed.

**2. ECE (Guo's formula, M = 15 equal-width bins):**
```python
import numpy as np
def ece(conf, correct, n_bins=15):
    conf, correct = np.asarray(conf), np.asarray(correct, float)
    edges = np.linspace(0, 1, n_bins + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            total += m.mean() * abs(correct[m].mean() - conf[m].mean())
    return total   # multiply by 100 to report in %
```
- Also report: ECE with 10 bins (Desai's setting), equal-mass ECE (sort by conf and split into 15 equal-size chunks), Brier = `np.mean((conf - correct)**2)`, and a bootstrap 95% CI (resample the test steps 1,000 times).
- **Reliability diagram:** for each bin, plot x = mean confidence and y = accuracy, together with the y = x diagonal. Print the count per bin under each bar. Use plain bars with no gradients.

**3. Temperature scaling (fit on the calibration split only, never on test).**
- Fit one T per head by minimizing NLL of the gold index. A grid search is simplest for a beginner: `T in np.arange(0.5, 5.01, 0.01)`, keeping the T with the lowest mean `-log softmax(z/T)[gold]`. Loop over examples because the target logits vary in length.
- Recompute `c' = p_target(T_t) * p_op(T_o)` and check joint ECE on the test split.
- If joint ECE is still high, add a final 1-D recalibration on the joint event: logistic regression (Platt) on `log c'` with label `correct`. Alternatively, grid-search the pair (T_t, T_o) to minimize the binary NLL or Brier of `c'` against `correct`. This calibrates the quantity the runtime thresholds. Avoid isotonic regression or histogram binning with small calibration sets (Kumar et al.: binning is sample-inefficient).
- Expect T around 1.1-1.4 in-domain (Desai and Durrett). A T above 2 on unseen sites signals strong shift.

**4. Risk-coverage curve and AURC:**
```python
order = np.argsort(-conf)                 # most confident first
corr = np.asarray(correct, float)[order]
k = np.arange(1, len(corr) + 1)
coverage = k / len(corr)
risk = 1 - np.cumsum(corr) / k            # error rate among the k most confident
aurc = risk.mean()                        # lower is better
```
Plot risk (y) against coverage (x). Also report coverage at 90% and 95% step accuracy (Kamath et al. report @80/90). Compare the raw product, the TS product and any calibrator on the same plot.

**5. Pick the deferral threshold** on the calibration split, then confirm it once on test:
- Choose a target step-error r (e.g., 5%). Find the largest k whose risk is at most r, and set `tau = conf[order][k-1]`.
- Safer variant (in the spirit of Geifman and El-Yaniv's SGR): use the one-sided Clopper-Pearson upper bound instead of the raw risk. `ub = scipy.stats.beta.ppf(1 - delta, errors + 1, k - errors)` with delta = 0.05, and require `ub <= r`.
- Two-threshold runtime (as in the tiered routing of arXiv 2510.01237 and the act/ask split of KnowNo): `c >= tau_act` -> execute; `tau_ask <= c < tau_act` -> hand control to the planner LLM; `c < tau_ask` -> ask the user.
- Use a stricter `tau_act` for irreversible ops (submit, pay, delete). SafeGround's motivation is exactly "erroneous payment approvals", and AgentAbstain names "post-hoc abstention" as a failure mode.
- For the cascade, also measure planner-LLM accuracy **on the deferred steps**. System accuracy = `coverage * acc(answered) + (1 - coverage) * acc_planner(deferred)`. Plot it against the deferral rate (the cost) and pick the operating point within the LLM-call budget, as FrugalGPT and Gupta et al. do.

#### Pitfalls
- **ECE bin sensitivity.** The ECE value and even method rankings change with the bin count and scheme (Nixon et al.). With sharp predictions, most steps fall in the 0.9-1.0 bin. Always state M and the scheme, show bin counts, and add equal-mass ECE (Roelofs et al.) and Brier.
- **Small-sample bias.** Plug-in ECE after scaling under-reports the true error (Kumar et al.). Use bootstrap CIs, and do not claim "calibrated" from an ECE difference smaller than the CI width.
- **Calibrating a product.** Calibrated heads do not imply a calibrated product, because the heads share an encoder and their errors are correlated. Evaluate and fit on the joint correctness event.
- **Fitting T on the wrong data.** Fitting on training data gives T of about 1 and no fix. Fitting on test data leaks. Use a held-out, site-disjoint calibration split.
- **Confusing calibration with ranking.** TS does not move the risk-coverage curve much (Xin et al.). Choose the threshold from the risk-coverage curve and use calibration to make the threshold interpretable.
- **Domain shift.** In-domain-fitted T does not fix OOD (Desai and Durrett: HellaSWAG ECE 12.62 -> 12.83 for BERT). Report unseen-site results separately; label smoothing or OOD calibration data (Kamath et al.) help.
- **Per-step vs per-task.** A per-step threshold of 95% still compounds to about 0.95^n over an n-step task. State whether r is per step or per task.

### Gaps
- No paper found that gives a principled rule for setting two thresholds (planner vs user) jointly; the two-threshold scheme above is an engineering inference.
- The Clopper-Pearson variant above is a standard simplification. I did not verify that it matches SGR's exact bound (SGR uses its own numerical binomial-tail lemma and binary search).

---

## Q3. Is there published work on calibrated deferral for web/GUI agents, tool use, or small-to-large model routing, and what did it find?

### Takeaway
Yes, and most of it is recent (2023-2026):
- **Ask for help when unsure:** KnowNo (conformal prediction for LLM planners, 10-24% less human help at guaranteed success).
- **GUI-specific:** SafeGround (FDR-controlled GUI-grounding cascade to Gemini, +5.38 pp system accuracy on ScreenSpot-Pro), Argus (NeurIPS 2026 benchmark of 27 UQ methods for computer-use agents), HyperClick (RL to make GUI-click confidence calibrated).
- **Tool-use agents are miscalibrated:** "Confidence Dichotomy" (web-search tools cause overconfidence) and AgentAbstain (best agent only 59.5% paired act/abstain accuracy).
- **Small-to-large routing:** FrugalGPT (up to 98% cost reduction), Gupta et al. (max-softmax deferral, Chow's rule, is "remarkably hard to" beat), RouteLLM (over 2x cost cut).

I found no paper on calibrated deferral from a small fine-tuned DOM-element encoder to an LLM planner, which is DOMPilot's exact setup. "RLCD" in TypeSafe AI's sense has no paper.

### Cited Findings

#### Agents asking for help / abstaining
- **Ren et al. "Robots That Ask For Help: Uncertainty Alignment for Large Language Model Planners" (KnowNo). CoRL 2023 (oral). arXiv 2307.01928.**
  - **Method:** an LLM proposes multiple-choice next actions. Conformal prediction, calibrated on held-out scenarios, turns next-token probabilities into a prediction set. If the set is a singleton, the robot acts; otherwise it asks a human. A user-specified level 1 - epsilon gives the guarantee that tasks succeed in 1 - epsilon of scenarios.
  - **Results:** it reduced help needed "by 10-24% as compared to baseline approaches", with up to 24% less help than the uncalibrated "Simple Set" baseline in more ambiguous settings. No model fine-tuning is required.
  - **DOMPilot should borrow:** the prediction-set view. If several candidate elements are needed to reach about 95% cumulative probability, ask; the set itself is a good "did you mean A or B?" prompt for the user.
  
  — [arXiv 2307.01928](https://arxiv.org/abs/2307.01928)
- **Liu et al. "AgentAbstain: Do LLM Agents Know When Not to Act?" arXiv 2607.10059 (July 2026).**
  - **Benchmark:** 263 paired tasks (should-act vs should-abstain) across 42 executable sandbox environments and 8 abstention scenarios.
  - **Results:** across 17 frontier LLMs in 4 harnesses, the best agent (Gemini 3.1 Pro) gets only 59.5% paired accuracy. Abstention ability is "largely independent of general task-solving capability". A key failure mode is "post-hoc abstention": executing irreversible actions before noticing the trigger.
  - **DOMPilot should borrow:** do not assume the fallback planner LLM is itself a reliable judge of when to stop; test the planner on should-abstain cases too.
  
  — [arXiv 2607.10059](https://arxiv.org/abs/2607.10059)
- **Xuan, Zeng, Qi, Xiao, Wang, Yokoya. "The Confidence Dichotomy: Analyzing and Mitigating Miscalibration in Tool-Use Agents." arXiv 2601.07264 (Jan 2026).**
  - **Findings:** verbalized confidence of tool-use agents is tool-dependent. Evidence tools (web search) "systematically induce severe overconfidence", while verification tools (code interpreter) mitigate it. An RL fine-tuning framework that jointly rewards accuracy and calibration (including a weighted Brier-score reward) improves calibration and generalizes to noisy web settings.
  - I did not extract clean numeric results [gap].
  
  — [arXiv 2601.07264](https://arxiv.org/abs/2601.07264)

#### GUI / computer-use agents
- **Wang, Fan, Wang. "SafeGround: Know When to Trust GUI Grounding Models via Uncertainty Calibration." arXiv 2602.02419 (Feb 2026).**
  - **Method:** uncertainty is computed from the spatial dispersion of stochastic samples, so it works with any model and needs no internals. A Learn-Then-Test calibration step picks a threshold with finite-sample FDR control at risk level alpha. Low-uncertainty predictions are executed, and high-uncertainty ones are abstained or **cascaded to a stronger model (Gemini)**.
  - **Results:** on ScreenSpot-Pro, cascading with Holo1.5-7B reaches 58.66% accuracy at risk level 0.34, "improving over Gemini-only inference by 5.38% points".
  - **DOMPilot should borrow:** this is the closest published analogue of DOMPilot's small-model-to-big-model deferral for UI actions. Frame DOMPilot's threshold as a user-chosen risk level calibrated on held-out data, and report system accuracy of the cascade vs LLM-only.
  
  — [arXiv 2602.02419](https://arxiv.org/abs/2602.02419)
- **Kumar et al. "Uncertainty Quantification for Computer-Use Agents: A Benchmark across Vision-Language Models and GUI Grounding Datasets" (Argus). Accepted at NeurIPS 2026. arXiv 2606.25760.**
  - **Benchmark:** 27 post-hoc UQ methods × 4 open-weight VLM agents × 4 datasets, plus 8 methods on 3 closed-source vendors.
  - **Findings:** "selective transfer". UQ rankings are stable across datasets for a fixed model (Spearman rho up to 0.969) but degrade across model classes (cross-tier transfer averages only +0.08). Hidden-state and density methods are the most stable open-weight family. Conformal click regions shrink 40-60% when the UQ is calibrated, but coverage degrades under calibration/test or interface mismatch.
  - **DOMPilot should borrow:** calibrate and choose the threshold on DOMPilot's own model and interface; do not copy thresholds from other systems.
  
  — [arXiv 2606.25760](https://arxiv.org/abs/2606.25760)
- **Zhang et al. "Enhancing Trustworthy GUI Grounding via Self-Critiqued Reinforcement Learning" (HyperClick). arXiv 2510.27266 (Oct 2025).**
  - SFT- and RL-trained GUI grounding models give "confidence signals that are poorly aligned with actual grounding correctness". HyperClick adds a confidence-alignment reward so the policy outputs a click plus an explicit confidence, which "supports confidence-based abstention in GUI automation".
  - Numbers not extracted [gap].
  
  — [arXiv 2510.27266](https://arxiv.org/abs/2510.27266)
- **"Uncertainty-Aware GUI Agent: Adaptive Perception through Component Recommendation and Human-in-the-Loop Refinement" (RecAgent). arXiv 2508.04025.** It separates perceptual uncertainty from decision uncertainty and asks the user for feedback in ambiguous decision situations. This is known only from the search-result abstract, not read in full [partially verified]. — [arXiv 2508.04025](https://arxiv.org/abs/2508.04025)

#### Small-to-large routing / cascades
- **Chen, Zaharia, Zou. "FrugalGPT: How to Use Large Language Models While Reducing Cost and Improving Performance." arXiv 2305.05176 (2023).**
  - **Method:** an LLM cascade queries models in order. A learned generation-scoring function (a DistilBERT regression model in their experiments) scores each answer; the cascade returns the answer if the score is above a threshold tau_i, otherwise it queries the next model. The thresholds are found by constrained optimization under a budget.
  - **Results:** it matches the best individual LLM (GPT-4) "with up to 98% cost reduction" or improves accuracy over GPT-4 by 4% at the same cost.
  
  — [arXiv 2305.05176](https://arxiv.org/abs/2305.05176)
- **Gupta, Narasimhan, Jitkrittum, Rawat, Menon, Kumar. "Language Model Cascades: Token-level uncertainty and beyond." arXiv 2404.10136 (2024).**
  - **Findings:** for classification cascades, deferring on predicted-class uncertainty (the max softmax probability, i.e., Chow's rule) is theoretically and practically favored and "remarkably hard to" beat. For generative LMs, sequence-level uncertainty suffers from length bias. Learned post-hoc deferral rules over token-level uncertainty quantiles (FLAN-T5) do better, and adding embeddings helps further.
  - **DOMPilot should borrow:** DOMPilot's encoder is a *classifier*, so Chow's rule (defer when max prob is low) is the right default.
  
  — [arXiv 2404.10136](https://arxiv.org/abs/2404.10136)
- **Ong et al. "RouteLLM: Learning to Route LLMs with Preference Data." arXiv 2406.18665 (2024).** Routers trained on human preference data choose between a strong and a weak LLM, reducing cost "by over 2 times in certain cases" without hurting quality, and transfer when the model pair changes. — [arXiv 2406.18665](https://arxiv.org/abs/2406.18665)
- **Nandakishor M. "Confidence-Aware Routing for Large Language Model Reliability Enhancement: A Multi-Signal Approach to Pre-Generation Hallucination Mitigation." arXiv 2510.01237, v1 submitted 23 Sep 2025.** It exists, is single-author, and has no venue listed. arXiv shows the author as "Nandakishor M"; the full surname "Mukkunnoth" is not shown there [unverified].
  - **Method:** before generation it combines three signals (semantic alignment of internal representations with reference embeddings, convergence across layers, and a learned confidence estimator) into one score. The score routes each query to local generation (high), RAG (medium), a larger model (low) or human review (very low). Thresholds were "empirically set" on validation at tau_high = 0.75, tau_med = 0.55 and tau_low = 0.35.
  - **Data:** Natural Questions, TriviaQA and HotpotQA, plus a custom dataset.
  - **Table I:**

    | Method | Hallucination detection | False positive | F1 | Cost |
    |---|---|---|---|---|
    | Baseline | 0.42 | 0.15 | 0.61 | 1.0x |
    | SelfCheckGPT | 0.68 | 0.12 | 0.76 | 4.2x |
    | RAG (always) | 0.71 | 0.08 | 0.80 | 2.8x |
    | Ours | 0.74 | 0.09 | 0.82 | 1.6x |

  - The abstract claims about 40% lower cost than post-hoc methods. I found no ECE or reliability diagram in the extracted text, so it does not show its score is *calibrated*, only that it routes. Weak evidence: single author, thin experimental detail.
  - **DOMPilot should borrow:** only the four-tier action ladder idea.
  
  — [arXiv 2510.01237](https://arxiv.org/abs/2510.01237)

#### "RLCD" (TypeSafe AI's Jev)
- TypeSafe AI uses "Reinforcement Learning for Calibrated Decisions (RLCD)" as the name of the training method behind Jev, its "System One" model. The stated goal is to return decisions with calibrated probabilities instead of text. These are secondary sources, not a paper. — [envisioning.com vocab entry](https://www.envisioning.com/vocab/rlcd-reinforcement-learning-for-calibrated-decisions); [dsebastien.net](https://www.dsebastien.net/reinforcement-learning-for-calibrated-decisions-rlcd/)
- A Portuguese-language explainer states that TypeSafe has not published a paper or technical report describing the RLCD algorithm. Envisioning says RLCD is described only in TypeSafe's blog post and press coverage. — [horadecodar.com.br](https://horadecodar.com.br/rlcd/); [envisioning.com](https://www.envisioning.com/vocab/rlcd-reinforcement-learning-for-calibrated-decisions)
- **Name collision (verified):** "RLCD: Reinforcement Learning from Contrastive Distillation for Language Model Alignment" by Kevin Yang, Dan Klein, Asli Celikyilmaz, Nanyun Peng and Yuandong Tian, ICLR 2024, arXiv 2307.12950. It is an RLHF-style alignment method unrelated to calibration. — [arXiv 2307.12950](https://arxiv.org/abs/2307.12950)

### Inferences
- **The closest published design to DOMPilot's is SafeGround.** It pairs a small UI-action model with uncertainty, calibrates a threshold on held-out data at a chosen risk level, and cascades to a big model. Its result (+5.38 pp over big-model-only) shows a well-calibrated cascade can beat the big model alone, not just save cost.
- **The default deferral rule is well supported.** Gupta et al. (Chow's rule is hard to beat for classifiers) and Varshney et al. (MaxProb is hard to beat) support a simple confidence threshold as DOMPilot's default. A learned calibrator (Kamath et al.) is the next step only if the risk-coverage curve on unseen sites is poor.
- **Planner fallback needs testing, not assuming.** Tool-using LLM agents are themselves miscalibrated and abstain poorly (Xuan et al.; AgentAbstain). DOMPilot's fallback planner LLM is therefore not automatically a safe judge. Measure planner accuracy on the deferred steps, and keep "ask the user" as the last tier.
- **Jev's calibration claim cannot be compared.** Its probabilities are "calibrated" by a method with no paper, so DOMPilot cannot compare against it on method, only possibly on behavior. DOMPilot's write-up can honestly claim to use the *published* tools (ECE, reliability diagrams, TS, risk-coverage, SGR / conformal thresholds) that Jev's marketing does not document.

### Gaps
- No paper found on calibrated deferral for **DOM/HTML-based** web agents that use a small fine-tuned encoder as the first stage. The GUI work above is screenshot/coordinate-based (VLMs).
- Numeric results for "The Confidence Dichotomy" (arXiv 2601.07264) and HyperClick (arXiv 2510.27266) were not extracted.
- RecAgent (arXiv 2508.04025) is known only from its abstract via search.
- A cited "Calibration for Tool-Using Language Agents" (Findings of EMNLP 2024) appeared only inside a low-quality 2026 preprint's reference list (ijcope.org, "Calibrated Act-Ask-Abstain Gating"). Its existence was not verified.
- No TypeSafe primary document (blog or docs page) was fetched directly. RLCD details rest on secondary sources that themselves say no technical description exists.
- Learning-to-defer theory (e.g., Madras et al. 2018; Mozannar and Sontag 2020) was not covered or verified in this session.
