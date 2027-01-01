import argparse
from concurrent.futures import TimeoutError as CaptureTimeout
import csv
import os
import socket
import sys
import json
import threading
import time
from datetime import datetime, timezone
from queue import Empty, Full, Queue
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from picamera2 import MappedArray, Picamera2
from PIL import Image, ImageDraw, ImageFont, ImageOps
from speedcam_digit_reader import read_printed_speed, read_speed
from speedcam_ring_test import compare_box_readers

HOME = Path.home()
ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("SPEEDCAM_DATA", HOME / ".local/share/speedcam-data")).expanduser()
MODELS = Path(os.environ.get("SPEEDCAM_MODELS", ROOT / "models")).expanduser()
LOW_SIZE = (640, 480)
HIGH_SIZE = (1296, 972)
sys.path.insert(0, str(Path(os.environ.get("SPEEDCAM_LCD_DRIVER", HOME / "1.44inch-LCD-HAT-Code/RaspberryPi/python")).expanduser()))


def high_resolution_crop(request, box):
    x1, y1, x2, y2 = box
    high_w, high_h = HIGH_SIZE
    low_w, low_h = LOW_SIZE
    left, right = round(x1 * high_w / low_w), round(x2 * high_w / low_w)
    top, bottom = round(y1 * high_h / low_h), round(y2 * high_h / low_h)
    with MappedArray(request, "main") as mapped:
        return cv2.rotate(mapped.array[high_h-bottom:high_h-top, high_w-right:high_w-left],
                          cv2.ROTATE_180)


def can_retry_box(box):
    x1, y1, x2, y2 = box
    width, height = x2 - x1, y2 - y1
    return 15 <= width <= 140 and 15 <= height <= 145 and 0.65 <= width / height <= 1.45


def open_display(hdmi):
    if not hdmi:
        import LCD_1in44

        lcd = LCD_1in44.LCD()
        lcd.LCD_Init(LCD_1in44.SCAN_DIR_DFT)
        def show(frame):
            lcd.LCD_ShowImage(frame.transpose(Image.Transpose.ROTATE_180), 0, 0)

        return show, lcd.GPIO_KEY1_PIN, lcd.GPIO_KEY3_PIN

    import pygame
    from pygame._sdl2.video import Renderer, Texture, Window

    pygame.display.init()
    window = Window("Speed sign preview", size=(640, 480))
    window.set_fullscreen(desktop=True)
    renderer = Renderer(window, accelerated=True)
    renderer.logical_size = (320, 240)
    texture = Texture(renderer, (320, 240), streaming=True)

    def show(frame):
        for event in pygame.event.get():
            if event.type == pygame.QUIT or (
                event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_q)
            ):
                raise KeyboardInterrupt
        frame = frame.resize((320, 240), Image.Resampling.BILINEAR)
        texture.update(pygame.image.frombuffer(frame.tobytes(), frame.size, "RGB"))
        renderer.clear()
        texture.draw()
        renderer.present()

    return show


def load_model(filename, threads=2):
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    session = ort.InferenceSession(
        str(MODELS / filename), options, providers=["CPUExecutionProvider"]
    )
    return session


def predict(model, rgb):
    input_info = model.get_inputs()[0]
    tensor = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None], dtype=np.float32)
    tensor /= 255.0
    return model.run(None, {input_info.name: tensor})[0]


class ServiceWatchdog:
    def __init__(self):
        address = os.environ.get("NOTIFY_SOCKET")
        interval = int(os.environ.get("WATCHDOG_USEC", "0")) / 1_000_000
        owner = int(os.environ.get("WATCHDOG_PID", str(os.getpid())))
        self.enabled = bool(address and interval and owner == os.getpid())
        self.address = "\0" + address[1:] if address and address.startswith("@") else address
        self.interval = min(1.0, interval / 3)
        self.next_ping = 0.0
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) if self.enabled else None
        if self.sock is not None:
            self.sock.setblocking(False)

    def frame_presented(self):
        now = time.monotonic()
        if self.sock is not None and now >= self.next_ping:
            message = b"READY=1\nWATCHDOG=1" if self.next_ping == 0.0 else b"WATCHDOG=1"
            self.sock.sendto(message, self.address)
            self.next_ping = now + self.interval


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hdmi", action="store_true")
    parser.add_argument("--record", action="store_true", help="save detected sign crops and predictions")
    parser.add_argument("--compare-ring", action="store_true", help="log both detectors without changing the overlay")
    parser.add_argument("--record-road", action="store_true", help="record camera video independently of detection")
    args = parser.parse_args()
    if args.hdmi and args.record_road:
        parser.error("--record-road uses the high-resolution LCD camera stream")
    run_live(args.hdmi, args.record, args.compare_ring, args.record_road)


def write_crops(directory, samples, recording_done):
    try:
        with (directory / "predictions.csv").open("w", newline="", encoding="utf-8") as manifest:
            writer = csv.writer(manifest)
            writer.writerow(("file", "captured_utc", "prediction_kmh", "classifier_score",
                             "detector_score", "x1", "y1", "x2", "y2"))
            while not recording_done.is_set() or not samples.empty():
                try:
                    filename, image, metadata = samples.get(timeout=0.2)
                except Empty:
                    continue
                Image.fromarray(image).save(directory / filename, quality=92)
                writer.writerow((filename, *metadata))
                manifest.flush()
    except OSError as error:
        print(f"Crop recording stopped: {error}", file=sys.stderr, flush=True)
        recording_done.set()


def run_live(hdmi, record=False, compare_ring=False, record_road=False):
    watchdog = ServiceWatchdog()
    lcd_session = None
    if hdmi:
        show = open_display(True)
    else:
        from speedcam_lcd_mode import LCDSession

        show, key1, key3 = open_display(False)
        lcd_session = LCDSession(DATA, key1)
        mark_dir = DATA / "timing"
        mark_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
        mark_path = mark_dir / f"{stamp}-daytime-marks.jsonl"
        last_mark = float("-inf")

        def mark_sign():
            nonlocal last_mark
            now = time.monotonic()
            if now - last_mark < .35:
                return
            last_mark = now
            try:
                with mark_path.open("a") as log:
                    log.write(json.dumps({"utc": datetime.now(timezone.utc).isoformat()}) + "\n")
            except OSError as error:
                print(f"Sign mark not saved: {error}", file=sys.stderr, flush=True)

        key3.when_activated = mark_sign
    font = ImageFont.truetype("DejaVuSans-Bold.ttf", 26 if hdmi else 28)
    status_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 12) if not hdmi else None
    frames = Queue(maxsize=1)
    stop = threading.Event()
    result = None
    last_speed = None
    status = "Loading models"
    recognition_progress = time.monotonic()
    recognition_failed = threading.Event()
    last_camera_frame = 0.0
    latest_frame = None
    samples = Queue(maxsize=8)
    recording_done = threading.Event()
    recorder = None
    comparison = None
    comparison_frames = Queue(maxsize=4)
    comparison_done = threading.Event()
    if compare_ring:
        from speedcam_ring_test import record_comparison

        comparison_dir = DATA / "comparisons" / datetime.now(timezone.utc).strftime(
            "%Y%m%dT%H%M%S_%fZ"
        )
        comparison_dir.mkdir(parents=True)
        comparison = threading.Thread(
            target=record_comparison,
            args=(comparison_dir, comparison_frames, comparison_done),
            daemon=True,
        )
        print(f"Red-ring comparison recording to {comparison_dir}", flush=True)
    if record:
        directory = DATA / "recordings" / datetime.now(timezone.utc).strftime(
            "%Y%m%dT%H%M%S_%fZ"
        )
        directory.mkdir(parents=True)
        recorder = threading.Thread(
            target=write_crops, args=(directory, samples, recording_done), daemon=True
        )
        print(f"Recording up to 300 crops to {directory}", flush=True)

    def recognise():
        nonlocal result, status, last_speed, recognition_progress
        saved = 0
        last_saved = float("-inf")
        last_compared = float("-inf")
        request = None
        try:
            detector = load_model("detect.onnx", threads=1)
            led_fallback = None
            if not hdmi:
                try:
                    from speedcam_led_fallback import LedFallback
                    led_fallback = LedFallback(MODELS)
                    print("Guarded high-resolution LED fallback ready", flush=True)
                except (ImportError, OSError, ValueError, KeyError) as error:
                    print(f"LED fallback unavailable: {error}", file=sys.stderr, flush=True)
            height, width = detector.get_inputs()[0].shape[-2:]
            scale = min(width / 640, height / 480)
            sw, sh = round(640 * scale), round(480 * scale)
            left, top = (width - sw) // 2, (height - sh) // 2
            status = "Looking for signs"
            while not stop.is_set():
                if request is not None:
                    request.release()
                    request = None
                recognition_progress = time.monotonic()
                try:
                    captured, captured_utc, frame, request = frames.get(timeout=0.2)
                except Empty:
                    continue
                image = np.full((height, width, 3), 114, dtype=np.uint8)
                image[top:top + sh, left:left + sw] = cv2.resize(frame, (sw, sh))
                inference_start = time.monotonic()
                rows = predict(detector, image)[0].T
                if lcd_session is not None:
                    lcd_session.inferred(time.monotonic() - inference_start)
                scores = rows[:, 4:].max(axis=1)
                index = int(scores.argmax())
                detector_score = float(scores[index])
                x, y, w, h = rows[index, :4]
                x1 = max(0, int((x - w / 2 - left) / scale))
                y1 = max(0, int((y - h / 2 - top) / scale))
                x2 = min(640, int((x + w / 2 - left) / scale))
                y2 = min(480, int((y + h / 2 - top) / scale))
                box = (x1, y1, x2, y2) if detector_score >= 0.30 and x2 > x1 and y2 > y1 else None
                speed = None
                paired_reading = None
                fallback = None
                if box:
                    sign_crop = frame[y1:y2, x1:x2]
                    speed = (read_speed(sign_crop, printed_topology=True) if hdmi
                             else read_printed_speed(sign_crop))
                    display_speed = speed
                    if not hdmi:
                        paired_reading = compare_box_readers(frame, box, speed)
                        _, _, display_speed = paired_reading
                        retry_existing = can_retry_box(box)
                        w, h = x2 - x1, y2 - y1
                        retry_small_led = (led_fallback is not None and 10 <= min(w, h) < 15
                                           and 0.65 <= w / h <= 1.45)
                        if (request is not None and speed is None and paired_reading[0] is None
                                and (retry_existing or retry_small_led)):
                            started = time.monotonic()
                            larger = high_resolution_crop(request, box)
                            if led_fallback is None:
                                h, w = larger.shape[:2]
                                _, retry_mode, retry_speed = compare_box_readers(
                                    larger, (0, 0, w, h), read_printed_speed(larger)
                                )
                            else:
                                retry_mode, retry_speed = led_fallback.read_high_resolution(
                                    larger, try_existing=retry_existing
                                )
                            fallback = (retry_mode, retry_speed,
                                        round((time.monotonic() - started) * 1000, 1), larger)
                            display_speed = retry_speed
                    if display_speed is not None and display_speed < 10:
                        display_speed = None
                    if display_speed is not None:
                        last_speed = display_speed, time.monotonic()
                    caption = f"{display_speed} km/h" if display_speed is not None else "Uncertain"
                    result = captured, time.monotonic(), (x1, y1, x2 - 1, y2 - 1), caption
                else:
                    result = None
                if comparison and not comparison_done.is_set() and captured - last_compared >= 0.5:
                    try:
                        comparison_frames.put_nowait(
                            (captured_utc, frame, speed, detector_score, box, paired_reading, fallback)
                        )
                    except Full:
                        pass
                    last_compared = captured
                if box is None:
                    continue
                if (record and saved < 300 and captured - last_saved >= 0.5
                        and not recording_done.is_set()):
                    metadata = (captured_utc, speed, None,
                                round(detector_score, 4), x1, y1, x2, y2)
                    try:
                        samples.put_nowait((f"sign-{saved + 1:04d}.jpg", sign_crop.copy(), metadata))
                    except Full:
                        continue
                    saved += 1
                    last_saved = captured
                    if saved == 300:
                        print("Crop recording limit reached (300). Preview continues.", flush=True)
        except Exception as error:
            status = "Recognition error"
            print(f"{status}: {error}", file=sys.stderr, flush=True)
            recognition_failed.set()
        finally:
            if request is not None:
                request.release()

    def drop_pending_frame():
        try:
            _, _, _, request = frames.get_nowait()
        except Empty:
            return
        if request is not None:
            request.release()

    def submit(frame, request=None):
        nonlocal latest_frame, last_camera_frame
        now = time.monotonic()
        last_camera_frame = now
        latest_frame = frame
        captured_utc = datetime.now(timezone.utc).isoformat() if record or compare_ring else None
        drop_pending_frame()
        frames.put_nowait((now, captured_utc, frame, request))

    def capture(camera):
        nonlocal status
        try:
            while not stop.is_set():
                submit(cv2.rotate(camera.capture_array(), cv2.ROTATE_180))
        except Exception as error:
            if not stop.is_set():
                status = "Camera error"
                print(f"{status}: {error}", file=sys.stderr, flush=True)

    with Picamera2() as camera:
        camera.configure(camera.create_preview_configuration(
            main={"size": LOW_SIZE if hdmi else HIGH_SIZE, "format": "BGR888"},
            lores=None if hdmi else {"size": LOW_SIZE, "format": "YUV420"},
            # Allow headroom for the encoder and the inference worker's camera requests.
            buffer_count=4 if hdmi else 6,
            controls={"FrameRate": 10.0},
        ))
        camera.start()
        road_encoder = None
        if record_road:
            from speedcam_road_recording import start_road_recording

            try:
                road_encoder = start_road_recording(camera, DATA / "road-footage", HIGH_SIZE)
            except Exception as error:
                print(f"Road recording unavailable: {error}", file=sys.stderr, flush=True)
        if recorder:
            recorder.start()
        if comparison:
            comparison.start()
        worker = threading.Thread(target=recognise, daemon=True)
        if hdmi:
            worker.start()
        producer = None
        if hdmi:
            producer = threading.Thread(target=capture, args=(camera,), daemon=True)
            producer.start()
        try:
            while True:
                if hdmi:
                    frame = latest_frame
                    if frame is None:
                        frame = np.zeros((480, 640, 3), dtype=np.uint8)
                else:
                    try:
                        request = camera.wait(camera.capture_request(wait=False), timeout=3)
                    except CaptureTimeout:
                        # A timed-out request can remain stuck in libcamera. Let
                        # systemd reopen the camera instead of blocking in teardown.
                        print("Camera frame stalled for 3 seconds; restarting preview", file=sys.stderr, flush=True)
                        os._exit(1)
                    try:
                        rgb = cv2.cvtColor(request.make_array("lores"), cv2.COLOR_YUV2RGB_I420)
                        frame = cv2.rotate(rgb, cv2.ROTATE_180)
                        submit(frame, request)
                    except BaseException:
                        request.release()
                        raise
                now = time.monotonic()
                video_active = hdmi or lcd_session.video_active(now)
                if video_active:
                    preview = Image.fromarray(frame)
                    if not hdmi:
                        video = preview.resize((128, 96), Image.Resampling.BILINEAR)
                        preview = Image.new("RGB", (128, 128), "black")
                        preview.paste(video)
                    draw = ImageDraw.Draw(preview)
                    detection = result
                    caption = status
                    if detection and now - detection[1] <= 2:
                        captured, _, box, caption = detection
                        if now - captured <= 2:
                            if not hdmi:
                                x1, y1, x2, y2 = box
                                box = x1 // 5, y1 // 5, x2 // 5, y2 // 5
                            draw.rectangle(box, outline="lime", width=3 if hdmi else 1)
                        elif hdmi:
                            caption += " (delayed)"
                    if hdmi:
                        draw.text((8, 6), caption, font=font, fill="white",
                                  stroke_width=2, stroke_fill="black")
                    elif last_speed is not None:
                        speed, read_at = last_speed
                        if now - read_at < 5:
                            draw.text((61, 112), str(speed), font=font, fill="white", anchor="mm")
                            draw.text((124, 113), "km/h", font=status_font, fill="white", anchor="rm")
                        else:
                            draw.text((4, 112), f"Last: {speed} km/h", font=status_font,
                                      fill="white", anchor="lm")
                    else:
                        if caption == "Looking for signs":
                            caption = "No sign" if detection is None else "Reading expired"
                        draw.text((64, 112), caption, font=status_font, fill="white", anchor="mm")
                else:
                    reading = last_speed
                    preview = lcd_session.make_speed_screen(reading, now)
                lcd_seconds = None
                if preview is not None:
                    lcd_start = time.monotonic()
                    show(preview)
                    if not hdmi and worker.ident is None:
                        # Present one real frame before loading the detector.
                        print("First LCD camera frame presented", flush=True)
                        worker.start()
                    lcd_seconds = time.monotonic() - lcd_start
                if lcd_session is not None:
                    lcd_session.sample(now, video_active, lcd_seconds)
                if watchdog.enabled:
                    if recognition_failed.is_set():
                        raise RuntimeError("Recognition stopped; restarting appliance")
                    healthy_at = time.monotonic()
                    if healthy_at - last_camera_frame < 3 and healthy_at - recognition_progress < 10:
                        watchdog.frame_presented()
                if hdmi:
                    stop.wait(0.03)
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            if lcd_session is not None:
                lcd_session.close()
            if road_encoder is not None:
                camera.stop_encoder(road_encoder)
            if producer:
                camera.stop()
                producer.join(timeout=1)
            drop_pending_frame()
            if worker.ident is not None:
                worker.join(timeout=3)
            if recorder:
                recording_done.set()
                recorder.join(timeout=5)
            if comparison:
                comparison_done.set()
                comparison.join(timeout=3)


if __name__ == "__main__":
    main()
