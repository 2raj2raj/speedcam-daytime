# Daytime speed sign camera

A standalone daytime speed-sign reader for a Raspberry Pi Zero 2 W, Camera Module 3 and Waveshare 1.44-inch LCD HAT. It uses auto exposure, an ONNX sign detector and printed/LED digit readers. Night driving is outside the tested scope. Use posted signs as the authority.

At startup the LCD shows video for 15 seconds, then switches to the speed view. Key 1 toggles the alignment preview. Key 3 logs a UTC sign mark. Road recording runs alongside detection and flushes completed clips about every ten seconds. A power cut can interrupt the open clip.

## Daytime road test

On a 108-minute daytime run with a Raspberry Pi Zero 2 W and Camera Module 3, the camera captured **9.99 frames/s** and the detector processed **1.10 frames/s** on average. At 100 km/h, that works out to about 25 metres between detection attempts.

The detailed log reached its 3,600-sample limit after 54 minutes 47 seconds. Of those 3,600 detector frames, 202 had a box and 58 produced a speed reading. Saved images allowed 30 of those readings to be checked visually. **29 matched the sign and one was wrong.** On a 10 km/h approach, the reader showed 10 three times, then showed **110** as the same sign filled more of the image.

These counts include repeated views of individual signs. The full route has no independent count of posted signs, so the proportion of signs missed is unknown. Treat the display as experimental and follow the posted limit.

I’m making this project available in the hope that others can improve it, especially its ability to spot small signs early and read them consistently as the vehicle approaches.

## Run on a Pi

Use 64-bit Raspberry Pi OS with a working Camera Module 3 and SPI enabled. Install the Waveshare Python driver from its [1.44-inch LCD HAT documentation](https://www.waveshare.com/wiki/1.44inch_LCD_HAT) and make its Python directory available as described below. Setup fetches and verifies the pinned detector. See [the model notes](models/README.md) for the optional LED templates.

```sh
sudo apt install curl python3-venv python3-picamera2 python3-gpiozero python3-lgpio fonts-dejavu-core
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
sh ./setup
sh ./run
```

The defaults are a Waveshare driver directory at ~/1.44inch-LCD-HAT-Code/RaspberryPi/python and runtime data at ~/.local/share/speedcam-data. Override these with SPEEDCAM_LCD_DRIVER and SPEEDCAM_DATA. SPEEDCAM_MODELS can point to an external asset directory. Recordings, comparison logs and Key 3 timestamps are stored under the runtime data directory.

## Start automatically

Place this directory at ~/.local/share/speedcam-app, including the configured virtual environment and local assets. Stop any existing camera application before enabling this service. On an appliance that boots without a login, enable user lingering.

```sh
mkdir -p ~/.config/systemd/user
cp deploy/speedcam-daytime.service ~/.config/systemd/user/
systemctl --user daemon-reload
loginctl enable-linger "$(id -un)"
systemctl --user enable --now speedcam-daytime.service
```

Use systemctl --user status speedcam-daytime.service to check service state. The road-footage directory contains raw H.264 clips; apply 180° rotation when viewing them with the original upside-down mounting.

## Asset and source provenance

Development started with [SudoSpeed](https://github.com/SudoQui/SudoSpeed). The Waveshare driver is a separate dependency. Setup retrieves the pinned detector directly from SudoSpeed. The project source is licensed under the [MIT License](LICENSE). Third-party drivers and model assets retain their own terms.
