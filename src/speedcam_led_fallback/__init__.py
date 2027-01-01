"""High-resolution LCD reader with a conservative LED template fallback."""
import numpy as np

from speedcam_digit_reader import read_printed_speed
from speedcam_ring_test import compare_box_readers

from .guard import AmbiguousSixtyGuard
from .led_reader import ALLOWED, LedTemplates, descriptor, digit_signal


class LedFallback:
    def __init__(self, directory):
        self.reader = LedTemplates(directory / "led-templates.npz")
        self.guard = AmbiguousSixtyGuard(directory / "ambiguous-sixty.npy")

    def read(self, crop):
        signal = digit_signal(crop)
        vector = descriptor(signal) if signal is not None else None
        if vector is None:
            return None

        # The small matrix-vector product stays single-threaded alongside capture.
        similarity = np.einsum("ij,j->i", self.reader.vectors, vector, optimize=False)
        scores = np.array([similarity[self.reader.labels == value].max() for value in ALLOWED])
        scores = self.guard.filter_scores(vector, scores)
        if scores is None:
            return None

        second, first = np.argsort(scores)[-2:]
        if scores[first] >= self.reader.minimum and scores[first] - scores[second] >= self.reader.margin:
            return ALLOWED[first]
        return None

    def read_high_resolution(self, crop, *, try_existing):
        if try_existing:
            height, width = crop.shape[:2]
            printed = read_printed_speed(crop)
            led, mode, speed = compare_box_readers(crop, (0, 0, width, height), printed)
            if printed is not None or led is not None:
                return mode, speed

        speed = self.read(crop)
        return ("LED-template", speed) if speed is not None else (None, None)
