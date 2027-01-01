# Daytime speed sign camera

A standalone daytime speed-sign reader for a Raspberry Pi Zero 2 W, Camera Module 3 and Waveshare 1.44-inch LCD HAT. It uses auto exposure, an ONNX sign detector and printed/LED digit readers. Night driving is outside the tested scope. Use posted signs as the authority.

At startup the LCD shows video for 15 seconds, then switches to the speed view. Key 1 toggles the alignment preview. Key 3 logs a UTC sign mark. Road recording runs alongside detection and flushes completed clips about every ten seconds. A power cut can interrupt the open clip.

## Run on a Pi

Use 64-bit Raspberry Pi OS with a working Camera Module 3 and SPI enabled. Install the Waveshare Python driver from its [1.44-inch LCD HAT documentation](https://www.waveshare.com/wiki/1.44inch_LCD_HAT) and make its Python directory available as described below. Supply the detector and LED assets described in [models/README.md](models/README.md).

```sh
sudo apt install python3-venv python3-picamera2 python3-gpiozero python3-lgpio fonts-dejavu-core
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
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

Development started with [SudoSpeed](https://github.com/SudoQui/SudoSpeed). The Waveshare driver is a separate dependency. This candidate keeps the deployed model assets out of Git pending a per-asset provenance and redistribution check. The project source is licensed under the [MIT License](LICENSE). Third-party drivers and model assets retain their own terms.
