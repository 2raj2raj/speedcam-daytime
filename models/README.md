# Runtime model assets

Run `sh ./setup` from the checkout to fetch and verify the required detector. Set `SPEEDCAM_MODELS` to use an external directory.

- detect.onnx, the compatible sign detector. The deployed file matches [SudoSpeed's upstream detector](https://github.com/SudoQui/SudoSpeed/blob/c794150081509a7c8c86611057f3ebba63ff392e/detect.onnx). Verify the downloaded file against SHA-256 8ecde4b29fa9a0b99c685f28e8198f7f7c8a98a10e0fda9cd221c9a631dae866.
- led-templates.npz and ambiguous-sixty.npy, the deployed high-resolution LED reader assets. When these are absent the preview uses its existing crop reader and reports that the specialised fallback is unavailable.

Git ignores these binaries. The optional LED assets were recovered from the deployed Pi. Their source images and redistribution terms have yet to be verified.
