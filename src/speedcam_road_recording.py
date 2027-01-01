"""Independent, segmented hardware H.264 road footage on the Pi."""

import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone

from picamera2.encoders import H264Encoder
from picamera2.outputs import Output

BITRATE = 3_000_000
FPS = 10
SEGMENT_SECONDS = 10
RESERVE_BYTES = 2 * 1024**3


class RoadOutput(Output):
    def __init__(self, directory, size):
        super().__init__()
        self.directory = directory
        self.size = size
        self.clip = None
        self.clip_number = 0
        self.clip_started = 0.0
        self.next_space_check = 0.0

    def start(self):
        self.directory.mkdir(parents=True, exist_ok=False)
        if shutil.disk_usage(self.directory).free < RESERVE_BYTES:
            raise OSError("SD card is below the 2 GiB recording reserve")
        (self.directory / "recording.json").write_text(json.dumps({
            "started_utc": datetime.now(timezone.utc).isoformat(),
            "size": self.size, "fps": FPS, "target_bitrate": BITRATE,
            "rotate_clockwise_degrees_to_upright": 180,
            "segment_target_seconds": SEGMENT_SECONDS,
        }, indent=2), encoding="utf-8")
        super().start()
        print(f"Road footage recording to {self.directory}", flush=True)

    def close_clip(self):
        if self.clip is not None:
            clip, self.clip = self.clip, None
            with clip:
                clip.flush()
                os.fsync(clip.fileno())

    def stop(self):
        super().stop()
        try:
            self.close_clip()
        except OSError as error:
            print(f"Road recording close failed: {error}", file=sys.stderr, flush=True)

    def outputframe(self, frame, keyframe=True, timestamp=None, packet=None, audio=False):
        if not self.recording or audio:
            return
        now = time.monotonic()
        try:
            if now >= self.next_space_check:
                self.next_space_check = now + 5
                if shutil.disk_usage(self.directory).free < RESERVE_BYTES:
                    raise OSError("SD card reached the 2 GiB recording reserve")
            if keyframe and (self.clip is None or now - self.clip_started >= SEGMENT_SECONDS):
                self.close_clip()
                self.clip_number += 1
                self.clip = (self.directory / f"road-{self.clip_number:04d}.h264").open("xb")
                self.clip_started = now
            if self.clip is not None:
                self.clip.write(frame)
        except OSError as error:
            self.stop()
            print(f"Road recording stopped: {error}", file=sys.stderr, flush=True)


def start_road_recording(camera, root, size):
    name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    output = RoadOutput(root / name, size)
    encoder = H264Encoder(bitrate=BITRATE, iperiod=2 * FPS, repeat=True,
                         framerate=FPS, enable_sps_framerate=True)
    try:
        camera.start_encoder(encoder, output, name="main")
    except Exception:
        output.stop()
        raise
    return encoder
