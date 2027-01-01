"""LCD alignment preview, speed-only display and persistent timing samples."""
from datetime import datetime, timezone
import json
import sys
import time

from PIL import Image, ImageDraw, ImageFont


class PreviewWindow:
    def __init__(self):
        self.startup_deadline = None
        self.video_override = None
        self.last_press = float("-inf")

    def start(self, now):
        if self.startup_deadline is None:
            self.startup_deadline = now + 15

    def key1(self, now):
        if now - self.last_press >= .15:
            self.last_press = now
            self.video_override = not self.active(now)

    def active(self, now):
        override = self.video_override
        if override is not None:
            return override
        return self.startup_deadline is not None and now < self.startup_deadline


class LCDSession:
    def __init__(self, data, key):
        self.window = PreviewWindow()
        self.key = key
        self.key.when_activated = self.key1
        self.speed_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 53)
        self.units_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 16)
        self.previous_screen = None
        self.loop_started = None
        self.previous_frame = None
        self.recognition = (0, 0.0)
        self.previous_recognition = self.recognition
        self.camera_frames = self.video_frames = self.speed_frames = 0
        self.max_camera_gap = 0.0
        self.max_lcd_ms = 0.0
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
        directory = data / "timing"
        self.log = None
        try:
            directory.mkdir(parents=True, exist_ok=True)
            self.log = (directory / f"{stamp}-lcd.jsonl").open("a", encoding="utf-8", buffering=1)
            print(f"LCD timing log {self.log.name}", flush=True)
        except OSError as error:
            print(f"LCD timing logging unavailable: {error}", file=sys.stderr, flush=True)

    def key1(self):
        self.window.key1(time.monotonic())

    def video_active(self, now):
        self.window.start(now)
        return self.window.active(now)

    def inferred(self, seconds):
        count, total = self.recognition
        self.recognition = (count + 1, total + seconds)

    def make_speed_screen(self, reading, now):
        speed, read_at = reading if reading is not None else (None, None)
        recent = read_at is None or now - read_at < 5
        key = ("speed", speed, recent)
        if self.previous_screen == key:
            return None
        image = Image.new("RGB", (128, 128), "black")
        draw = ImageDraw.Draw(image)
        if recent:
            draw.text((64, 54), str(speed) if speed is not None else "â€”",
                      font=self.speed_font, fill="white", anchor="mm")
            draw.text((64, 100), "km/h", font=self.units_font, fill="white", anchor="mm")
        else:
            draw.text((4, 112), f"Last: {speed} km/h", font=self.units_font,
                      fill="white", anchor="lm")
        self.previous_screen = key
        return image

    def sample(self, now, video, lcd_seconds):
        if self.loop_started is None:
            self.loop_started = now
        self.camera_frames += 1
        if self.previous_frame is not None:
            self.max_camera_gap = max(self.max_camera_gap, now - self.previous_frame)
        self.previous_frame = now
        if lcd_seconds is not None:
            self.max_lcd_ms = max(self.max_lcd_ms, lcd_seconds * 1000)
            if video:
                self.previous_screen = ("video", None)
                self.video_frames += 1
            else:
                self.speed_frames += 1
        elapsed = now - self.loop_started
        if elapsed >= 10:
            self.write_sample(elapsed)
            self.loop_started = now

    def write_sample(self, elapsed):
        count, total = self.recognition
        last_count, last_total = self.previous_recognition
        inferred = count - last_count
        sample = dict(utc=datetime.now(timezone.utc).isoformat(), seconds=round(elapsed, 3),
                      camera_frames=self.camera_frames, lcd_video_frames=self.video_frames,
                      lcd_speed_updates=self.speed_frames, max_camera_gap_ms=round(self.max_camera_gap*1000, 2),
                      max_lcd_ms=round(self.max_lcd_ms, 2), inferences=inferred,
                      mean_inference_ms=round((total-last_total)*1000/inferred, 2) if inferred else None)
        try:
            if self.log is not None:
                self.log.write(json.dumps(sample) + "\n")
                self.log.flush()
        except OSError as error:
            print(f"LCD timing logging stopped: {error}", file=sys.stderr, flush=True)
            self.log = None
        self.previous_recognition = (count, total)
        self.camera_frames = self.video_frames = self.speed_frames = 0
        self.max_camera_gap = self.max_lcd_ms = 0.0

    def close(self):
        self.key.when_activated = None
        if self.log is not None:
            if self.camera_frames and self.loop_started is not None:
                self.write_sample(time.monotonic() - self.loop_started)
            if self.log is not None:
                self.log.close()
