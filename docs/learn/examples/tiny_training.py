"""A tiny 'model' learns to pick the right element (section 6). Pure Python + torch, CPU, 1 s.

Each element is described by 3 numbers: [word overlap with the command, is it a button, is it
a link]. The model has 3 weights; score = weights . features; softmax; cross-entropy; nudge.
"""
import torch

# one toy page, command "click the Sign in button": element 0 is right
features = torch.tensor([[1.0, 1.0, 0.0],    # button "Sign in"      (overlap, button)
                         [0.5, 0.0, 1.0],    # link "Sign up"        (some overlap, link)
                         [0.0, 0.0, 0.0]])   # input "Username"
right = torch.tensor(0)

weights = torch.zeros(3, requires_grad=True)          # the model knows nothing yet
opt = torch.optim.SGD([weights], lr=0.5)

for step in range(201):
    scores = features @ weights                        # one score per element
    loss = torch.nn.functional.cross_entropy(scores.unsqueeze(0), right.unsqueeze(0))
    opt.zero_grad()
    loss.backward()                                    # which way to nudge each weight
    opt.step()                                         # nudge
    if step % 40 == 0:
        p = scores.softmax(-1)[0].item()
        print(f"step {step:3}: loss {loss.item():.3f}  p(right element) {p:.2f}  weights {[round(w, 2) for w in weights.tolist()]}")
