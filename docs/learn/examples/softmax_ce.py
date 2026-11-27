"""Softmax and cross-entropy on 3 made-up element scores (sections 3-4)."""
import math

scores = {'button "Sign in"': 4.0, 'link "Forgot password?"': 1.0, 'input "Username"': 0.5}

exp = {k: math.exp(v) for k, v in scores.items()}
total = sum(exp.values())
probs = {k: v / total for k, v in exp.items()}
for k, p in probs.items():
    print(f"{p:6.1%}  {k}")
print("probabilities add up to", round(sum(probs.values()), 6))

right = 'button "Sign in"'
print(f"\nloss if the right answer is {right}: {-math.log(probs[right]):.3f}  (small = good)")
wrong = 'input "Username"'
print(f"loss if the right answer were {wrong}: {-math.log(probs[wrong]):.3f}  (big = bad)")

# softmax can't say "nothing": even weak scores share all the probability
weak = [-3.0, -3.2, -3.1]
e = [math.exp(s) for s in weak]
print("\nall scores weak", weak, "-> probabilities", [round(x / sum(e), 2) for x in e], "(still adds up to 1)")
