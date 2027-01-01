# Runtime model assets

Supply these local files in this directory or set SPEEDCAM_MODELS to a directory containing them:

- detect.onnx, the compatible sign detector. The deployed file matches [SudoSpeed's upstream detector](https://github.com/SudoQui/SudoSpeed/blob/c794150081509a7c8c86611057f3ebba63ff392e/detect.onnx). Verify the downloaded file against SHA-256 8ecde4b29fa9a0b99c685f28e8198f7f7c8a98a10e0fda9cd221c9a631dae866.
- led-templates.npz and ambiguous-sixty.npy, the deployed high-resolution LED reader assets. When these are absent the preview uses its existing crop reader and reports that the specialised fallback is unavailable.

The local release candidate has the deployed copies. Git ignores these binaries. Verify the origin and redistribution terms of each asset before releasing it.
