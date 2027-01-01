"""Read speed-limit digits in a detector crop using shape templates."""

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

LIMITS = {5, 10, 15, 20, 25, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120, 130}
TEMPLATE_SIZE = (24, 36)


def shape(mask):
    x, y, w, h = cv2.boundingRect(mask)
    return cv2.resize(mask[y:y+h, x:x+w], TEMPLATE_SIZE, interpolation=cv2.INTER_AREA) / 255


@lru_cache(maxsize=1)
def templates():
    fonts = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    data = []
    for font in fonts:
        if not Path(font).is_file():
            continue
        for digit in range(10):
            image = Image.new("L", (100, 100))
            ImageDraw.Draw(image).text(
                (50, 50), str(digit), fill=255, anchor="mm",
                font=ImageFont.truetype(font, 72),
            )
            mask = (np.asarray(image) > 127).astype(np.uint8) * 255
            x, y, w, h = cv2.boundingRect(mask)
            data.append((digit, w/h, shape(mask)))
    return data


def lower_loop_digit(mask):
    """Distinguish similar 6 and 8 glyphs by their enclosed counters."""
    contours, hierarchy = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return None
    holes = []
    height, width = mask.shape
    for contour, relation in zip(contours, hierarchy[0]):
        if relation[3] < 0 or cv2.contourArea(contour) < 0.025 * width * height:
            continue
        moments = cv2.moments(contour)
        if moments["m00"]:
            holes.append(moments["m01"] / moments["m00"] / height)
    if len(holes) == 1 and holes[0] > 0.53:
        return 6
    if len(holes) == 2 and min(holes) < 0.47 < max(holes):
        return 8
    return None


def read_speed(rgb, *, printed_topology=False):
    height, width = rgb.shape[:2]
    if min(height, width) < 20:
        return None
    grey = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    threshold, _ = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = ((grey < min(max(threshold, 1), 160)) & (np.ptp(rgb, axis=2) < 95)).astype(np.uint8)
    _, components, stats, centres = cv2.connectedComponentsWithStats(mask)
    digits = []
    for index, (x, y, w, h, area) in enumerate(stats[1:], 1):
        cx, cy = centres[index]
        if (0.20 * height <= h <= 0.62 * height and w >= 2 and w <= 0.45 * width
                and area >= 0.005 * width * height and area >= 0.20 * w * h
                and 0.12 * width < cx < 0.88 * width
                and 0.23 * height < cy < 0.76 * height):
            digits.append((x, y, w, h, index))
    if not 1 <= len(digits) <= 3:
        return None
    if max(d[3] for d in digits) > 1.55 * min(d[3] for d in digits):
        return None

    value = ""
    for x, y, w, h, index in sorted(digits):
        if w / h <= 0.35:
            value += "1"
            continue
        digit_mask = (components[y:y+h, x:x+w] == index).astype(np.uint8) * 255
        glyph = shape(digit_mask)
        ranked = {}
        for digit, ratio, reference in templates():
            loss = float(np.abs(glyph - reference).mean()) + 0.16 * abs(np.log((w/h) / ratio))
            ranked[digit] = min(ranked.get(digit, 1.0), loss)
        if len(ranked) != 10:
            return None
        first, second = sorted(ranked, key=ranked.get)[:2]
        if printed_topology and {first, second} == {6, 8}:
            loop_digit = lower_loop_digit(digit_mask)
            if loop_digit is not None and ranked[loop_digit] <= min(0.34, ranked[first] + 0.10):
                value += str(loop_digit)
                continue
        if ranked[first] > 0.34 or ranked[second] - ranked[first] < 0.012:
            return None
        value += str(first)
    speed = int(value)
    return speed if speed in LIMITS and str(speed) == value else None


def read_printed_speed(rgb):
    speed = read_speed(rgb, printed_topology=True)
    if speed is not None:
        return speed
    height, width = rgb.shape[:2]
    if min(height, width) < 20:
        return None
    grey = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    yy, xx = np.ogrid[:height, :width]
    inner = np.hypot((xx + 0.5 - width / 2) / (width / 2),
                     (yy + 0.5 - height / 2) / (height / 2)) < 0.72
    background = float(np.median(grey[inner]))
    if background < 205:
        return None
    # On a washed-out white sign the digits can be brighter than the
    # normal reader's fixed cutoff. Require two thresholds to agree.
    readings = []
    for offset in (12, 20):
        ink = inner & (grey <= background - offset)
        mono = np.where(ink, 0, 255).astype(np.uint8)
        readings.append(read_speed(cv2.cvtColor(mono, cv2.COLOR_GRAY2RGB),
                                   printed_topology=True))
    return readings[0] if readings[0] == readings[1] else None
