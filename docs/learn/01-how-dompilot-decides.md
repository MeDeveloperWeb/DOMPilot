# How DOMPilot decides — the ideas behind the model

For Prakash. Read top to bottom; run each example (`.venv\Scripts\python docs\learn\examples\<file>.py`).
Each part: the idea in plain words → a tiny example → what it is in our code.

---

## 1. Text becomes numbers (tokens and embeddings)

A model can't read letters. A **tokenizer** cuts text into pieces ("tokens") and gives each a
number. The model then turns each number into a list of a few hundred numbers (an
**embedding**) that it learned during training: pieces with similar meaning get similar lists.

Run `examples/tokens.py` — it shows how our tokenizer cuts `click the Sign in button`.

In our code: `model.load_tokenizer()` and the `Collator` in `dompilot/model.py`.

## 2. The encoder reads a pair (instruction, element) together

Our model (MiniLM, 22.7M numbers inside) is an **encoder**: it reads a whole input at once and
lets every token look at every other token (that's "attention"). We give it **one pair** at a
time:

```
[CLS] click the Sign in button  [SEP]  button "Sign in"  [SEP]
```

Because instruction and element are read *together*, the model can check word-by-word whether
they match. This is called a **cross-encoder**. For a page with 40 elements we make 40 pairs.

In our code: `DOMPilot.encode()` in `model.py`.

## 3. One score per element → softmax → probabilities

For every pair the model outputs one number, a **score** (also called a *logit*): high = "this
element fits". **Softmax** turns the 40 scores into 40 probabilities that add up to 1:

```
p(i) = e^score(i) / sum over all j of e^score(j)
```

Run `examples/softmax_ce.py`. Notice: softmax *always* gives the probabilities to someone —
even if no element fits, one of them still gets the most. (That is exactly the problem we
measured in RESEARCH E16, and why v1.5 adds a `none` candidate.)

## 4. Learning = making the right answer more likely (cross-entropy)

During training we know the right element. The **loss** says how wrong the model is:

```
loss = -log( p(right element) )
```

p = 0.9 → loss 0.11 (good). p = 0.1 → loss 2.30 (bad). Training nudges all the model's numbers a
tiny bit in the direction that lowers the loss (**gradient descent**). `softmax_ce.py` shows the
loss for a good and a bad guess.

In our code: `compute_loss()` in `model.py` (element loss + op loss + value loss).

## 5. Three heads on one encoder

- **Element head:** the score of section 3.
- **Op head:** looks at the chosen pair and says CLICK / TYPE / SELECT (3 scores → softmax).
- **Value head:** for TYPE/SELECT, points at where the text to type *starts* and *ends* inside
  the instruction ("type **cheap flights to goa** into the search box") — it copies, never
  invents. Same trick as question-answering models.

## 6. The training loop

```
for each epoch (a full pass over the data):
    for each batch of 8 examples:
        scores = model(batch)          # forward pass
        loss   = compute_loss(...)     # how wrong
        loss.backward()                # which way to nudge every number
        optimizer.step()               # nudge (AdamW, learning rate 5e-5)
    evaluate on val                    # never trained on -> honest score
    keep best.pt if it improved
```

Run `examples/tiny_training.py`: a 3-number "model" learns to pick the right element in a toy
page in a few hundred steps. Watch the loss go down and the probability go up.

In our code: `dompilot/train.py` (runs on Kaggle's GPU).

## 7. Overfitting and why we keep a val set

A model can memorise its training examples and fail on new ones (**overfitting**). So 10% of
the tasks are never trained on (`val`), and the official test sets are run **once** at the end.
If val stops improving while training loss keeps falling, the model is memorising.

## 8. Confidence you can trust (calibration)

If the model says 0.9, it should be right about 90% of the time. Ours was a bit over-confident.
**Platt scaling** fits two numbers `a, b`: `p' = sigmoid(a · logit(p) + b)` on val. Then DOMPilot
acts only above a threshold (0.78) and hands the rest to the planner. Measured on unseen
websites: acts on ~2/3 of steps at 96–98% accuracy (RESEARCH E5).

---

## Exercises (answer in your own words)

1. Why do we read the instruction and the element *together* instead of separately?
2. A page has 3 elements with scores 2, 0, 0. What is p(first)? (Use softmax_ce.py.)
3. Why can softmax not say "nothing here matches"? How does v1.5 fix it?
4. What would happen if we evaluated only on the training data?
5. The model says 0.95 but is right only 70% of the time at that confidence. What is that called, and how did we fix it?
