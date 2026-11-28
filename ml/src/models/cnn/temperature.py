"""Temperature scaling: one number T that makes softmax(logits / T) match how often the model is right.

Label smoothing and CutMix make a network's top score less peaked than its accuracy deserves, and the app judges
answers with fixed thresholds on that score (0.70 "ask an expert", 0.85 "sure"). T is fitted on the VALIDATION split
only, stored in the checkpoint as `temperature`, and divided out wherever scores are produced. It never changes which
class is predicted, so accuracy and F1 are untouched. Checkpoints without the field use T = 1.
"""
from __future__ import annotations
import torch
from torch.nn import functional as F

MIN_T, MAX_T = 0.25, 4.0


def temperature_from_logits(logits: torch.Tensor, labels: torch.Tensor) -> dict:
    """Minimise cross-entropy of softmax(logits / T) over T. Returns T and the cross-entropy before and after."""
    # clone(): logits gathered under torch.inference_mode are "inference tensors", which autograd refuses to use
    logits, labels = logits.detach().float().cpu().clone(), labels.detach().long().cpu().clone()
    log_t = torch.zeros(1, requires_grad=True)
    optimizer = torch.optim.LBFGS([log_t], lr=0.1, max_iter=200, line_search_fn="strong_wolfe")

    def closure():
        optimizer.zero_grad()
        loss = F.cross_entropy(logits / log_t.exp(), labels)
        loss.backward()
        return loss

    optimizer.step(closure)
    t = float(log_t.detach().exp().clamp(MIN_T, MAX_T))
    return {"temperature": t, "nll_before": float(F.cross_entropy(logits, labels)),
            "nll_after": float(F.cross_entropy(logits / t, labels))}


@torch.inference_mode()
def collect_logits(model, loader, device, channels_last: bool = False):
    """Full-precision logits and labels of a loader, in order (no autocast, so they match score.py)."""
    model.eval()
    logits, labels = [], []
    for images, y in loader:
        images = images.to(device)
        if channels_last:
            images = images.contiguous(memory_format=torch.channels_last)
        logits.append(model(images).float().cpu())
        labels.append(y)
    return torch.cat(logits), torch.cat(labels)
