"""Veto 80 when the crop is closer to a known ambiguous LED 60."""
import numpy as np

class AmbiguousSixtyGuard:
    def __init__(self, path):
        self.examples = np.load(path, allow_pickle=False)

    def filter_scores(self, vector, values):
        # An ambiguous 60 is evidence against 80. It never casts a vote for 60.
        if values[2] == values.max() and float((self.examples @ vector).max()) >= values[2]:
            return None
        return values
