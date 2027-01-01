"""Offline evaluation of a red-ring candidate finder for Australian signs."""
import csv
import json
import sys
from itertools import islice
from pathlib import Path
from queue import Empty

import cv2
import numpy as np
from PIL import Image

from speedcam_digit_reader import read_speed


def red_ring_candidates(rgb):
    r, g, b = rgb.astype(np.int16).transpose(2, 0, 1)
    red = ((r >= 65) & (r - g >= 30) & (r - b >= 22)).astype(np.uint8)
    joined = cv2.morphologyEx(red, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if min(w, h) < 24 or not 0.68 <= w / h <= 1.45:
            continue
        yy, xx = np.ogrid[:h, :w]
        distance = np.hypot((xx + 0.5 - w / 2) / (w / 2), (yy + 0.5 - h / 2) / (h / 2))
        region = red[y:y + h, x:x + w]
        annulus = (distance >= 0.69) & (distance <= 1.04)
        angle = np.arctan2((yy + 0.5 - h / 2) / h, (xx + 0.5 - w / 2) / w)
        sectors = np.floor((angle + np.pi) * 8 / (2 * np.pi)).astype(int) % 8
        if any(region[annulus & (sectors == index)].mean() < 0.10 for index in range(8)):
            continue
        yield (x, y, w, h), distance


def read_ring(rgb, distance):
    grey = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    inner = distance < 0.72
    if np.median(grey[inner]) > 100:
        normalized = rgb.copy()
        normalized[~inner] = 255
        return "printed", read_speed(normalized)
    return "LED", read_led(grey, inner)


def read_led(grey, inner):
    bright = ((grey >= max(110, int(np.median(grey[inner])) + 45)) & inner).astype(np.uint8)
    size = max(3, round(min(grey.shape) * 0.022))
    joined = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, np.ones((size, size), np.uint8))
    normalized = np.repeat(((1 - joined) * 255)[..., None], 3, axis=2)
    return read_speed(normalized)


def compare_box_readers(rgb, box, printed):
    x1, y1, x2, y2 = box
    crop = rgb[y1:y2, x1:x2]
    height, width = crop.shape[:2]
    if min(height, width) < 20:
        return None, None, None
    yy, xx = np.ogrid[:height, :width]
    inner = np.hypot((xx + 0.5 - width / 2) / (width / 2),
                     (yy + 0.5 - height / 2) / (height / 2)) < 0.72
    led = read_led(cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY), inner)
    if printed is None and led is not None:
        return led, "LED", led
    if led is None and printed is not None:
        return led, "printed", printed
    return led, None, None


def record_comparison(directory, frames, done):
    """Write paired results for sampled frames, plus scene JPEGs for review."""
    image_count = 0
    try:
        with (directory / "comparison.csv").open("w", newline="", encoding="utf-8") as log:
            writer = csv.writer(log)
            writer.writerow(("captured_utc", "file", "current_speed", "current_score",
                             "current_box_xyxy", "red_ring_candidates", "box_led_speed",
                             "two_reader_mode", "two_reader_speed", "high_res_attempted",
                             "high_res_mode", "high_res_speed", "high_res_ms", "high_res_crop",
                             "display_speed"))
            for sample in range(3600):
                while True:
                    if done.is_set() and frames.empty():
                        return
                    try:
                        timestamp, rgb, speed, score, box, paired_reading, fallback = frames.get(timeout=0.2)
                        break
                    except Empty:
                        continue
                if paired_reading is None:
                    paired_reading = compare_box_readers(rgb, box, speed) if box else (None, None, None)
                led, mode, combined = paired_reading
                candidates = []
                for (x, y, w, h), distance in islice(red_ring_candidates(rgb), 8):
                    kind, value = read_ring(rgb[y:y+h, x:x+w], distance)
                    candidates.append({"box_xyxy": [x, y, x+w, y+h],
                                       "type": kind, "speed": value})
                filename = ""
                crop_filename = ""
                retry_mode, retry_speed, retry_ms, crop = fallback or (None, None, None, None)
                if image_count < 500 and (box or candidates or sample % 10 == 0):
                    filename = f"scene-{sample + 1:04d}.jpg"
                    Image.fromarray(rgb).save(directory / filename, quality=85)
                    if retry_speed is not None:
                        crop_filename = f"high-res-{sample + 1:04d}.png"
                        Image.fromarray(crop).save(directory / crop_filename)
                    image_count += 1
                displayed = combined if fallback is None else retry_speed
                if displayed is not None and displayed < 10:
                    displayed = None
                writer.writerow((timestamp, filename, speed, round(score, 4),
                                 json.dumps(box), json.dumps(candidates), led, mode, combined,
                                 int(fallback is not None), retry_mode, retry_speed, retry_ms,
                                 crop_filename, displayed))
                log.flush()
        print("Red-ring comparison reached the 3,600-frame limit.", flush=True)
    except Exception as error:
        print(f"Red-ring comparison stopped: {error}", file=sys.stderr, flush=True)
    finally:
        done.set()


def main():
    for name in sys.argv[1:]:
        rgb = np.asarray(Image.open(name).convert("RGB"))
        height, width = rgb.shape[:2]
        scale = min(640 / width, 1.0)
        if scale < 1:
            rgb = cv2.resize(rgb, (round(width * scale), round(height * scale)),
                             interpolation=cv2.INTER_AREA)
        results = []
        for (x, y, w, h), distance in red_ring_candidates(rgb):
            results.append((x, y, w, h, *read_ring(rgb[y:y + h, x:x + w], distance)))
        print(Path(name).name, sorted(results), flush=True)


if __name__ == "__main__":
    main()
