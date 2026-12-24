"""Visual fingerprints of frames, used to find moments that LOOK like the reference clips.

Uses OpenCLIP on the GPU when installed. If it is missing, falls back to a small
colour + texture + layout descriptor so the app still runs (less precise).
"""
from __future__ import annotations

import numpy as np
import cv2


class Embedder:
    def __init__(self, model: str = "ViT-B-32", pretrained: str = "laion2b_s34b_b79k", log=print):
        self.kind = "fallback"
        self._clip = None
        try:
            import torch
            import open_clip
            dev = "cuda" if torch.cuda.is_available() else "cpu"
            m, _, preprocess = open_clip.create_model_and_transforms(model, pretrained=pretrained)
            m.eval().to(dev)  # float32: GTX 16xx cards can give NaNs in fp16
            self._clip = (m, preprocess, dev, torch)
            self.kind = f"openclip-{model}-{dev}"
        except Exception as e:  # not installed / no internet for weights
            log(f"OpenCLIP unavailable ({type(e).__name__}); using simple visual descriptor")
        log(f"visual embedder: {self.kind}")

    def embed(self, frames: list[np.ndarray], batch: int = 32) -> np.ndarray:
        if not frames:
            return np.zeros((0, 1), np.float32)
        if self._clip is None:
            return np.stack([_fallback(f) for f in frames])
        m, preprocess, dev, torch = self._clip
        from PIL import Image
        outs = []
        with torch.no_grad():
            for i in range(0, len(frames), batch):
                x = torch.stack([preprocess(Image.fromarray(f)) for f in frames[i:i + batch]]).to(dev)
                e = m.encode_image(x).float()
                e = e / e.norm(dim=-1, keepdim=True)
                outs.append(e.cpu().numpy())
        return np.concatenate(outs).astype(np.float32)


def _fallback(frame: np.ndarray) -> np.ndarray:
    small = cv2.resize(frame, (64, 36), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
    hist = cv2.calcHist([hsv], [0, 1, 2], None, [8, 4, 4], [0, 180, 0, 256, 0, 256]).ravel()
    hist = hist / (hist.sum() + 1e-6)
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY).astype(np.float32)
    gx, gy = cv2.Sobel(gray, cv2.CV_32F, 1, 0), cv2.Sobel(gray, cv2.CV_32F, 0, 1)
    mag = np.sqrt(gx * gx + gy * gy)
    grid = cv2.resize(mag, (8, 6), interpolation=cv2.INTER_AREA).ravel()
    grid = grid / (np.linalg.norm(grid) + 1e-6)
    lay = cv2.resize(gray, (8, 6), interpolation=cv2.INTER_AREA).ravel() / 255.0
    v = np.concatenate([hist * 4, grid, lay - lay.mean()]).astype(np.float32)
    return v / (np.linalg.norm(v) + 1e-6)


def max_similarity(query: np.ndarray, refs: np.ndarray) -> np.ndarray:
    """For each query vector, the best cosine similarity to any reference vector."""
    if len(query) == 0 or len(refs) == 0:
        return np.zeros(len(query), np.float32)
    return (query @ refs.T).max(axis=1)
