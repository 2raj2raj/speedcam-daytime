"""Conservative fallback reader for LED sign crops from the full-resolution stream."""
from pathlib import Path

import cv2
import numpy as np

WIDTH, HEIGHT = 28, 16
ALLOWED = (40, 60, 80)
YY, XX = np.ogrid[:32, :32]
RADIUS = np.hypot((XX - 15.5) / 16, (YY - 15.5) / 16)
INNER = RADIUS < .67
RING = (.70 < RADIUS) & (RADIUS < .98)


def digit_signal(rgb):
    """Remove red light and normalize white or yellow digits against the sign face."""
    h, w = rgb.shape[:2]
    if min(h, w) < 20 or not .65 < w/h < 1.5:
        return None
    sign = cv2.resize(rgb, (32, 32), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    red, green, blue = sign.transpose(2,0,1)
    ring_red = red - (green + blue) / 2
    light = np.minimum(red, green)
    inner_level = np.percentile(light[INNER], 30)
    peak = np.percentile(light[INNER], 96)
    if np.mean(ring_red[RING] > 18) < .19 or inner_level > 117 or peak - inner_level < 22:
        return None
    signal = np.clip((light-inner_level-4)/(peak-inner_level-4), 0, 1)
    signal[~(RADIUS < .78)] = 0
    return signal


def descriptor(signal):
    digits = cv2.resize(signal[8:24,5:27], (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR)
    values = digits.ravel()
    norm = np.linalg.norm(values)
    return values / norm if norm > 0.1 else None


class LedTemplates:
    def __init__(self, model):
        with np.load(Path(model), allow_pickle=False) as data:
            self.vectors = data['vectors']
            self.labels = data['labels']
            self.minimum = float(data['minimum'])
            self.margin = float(data['margin'])

    def scores(self, rgb):
        signal = digit_signal(rgb)
        vector = descriptor(signal) if signal is not None else None
        if vector is None:
            return None
        similarities = self.vectors @ vector
        return {label: float(similarities[self.labels == label].max()) for label in ALLOWED}

    def read(self, rgb):
        scores = self.scores(rgb)
        if scores is None:
            return None
        first, second = sorted(scores, key=scores.get, reverse=True)[:2]
        if scores[first] >= self.minimum and scores[first] - scores[second] >= self.margin:
            return first
        return None
