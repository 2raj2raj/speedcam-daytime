# Runtime model assets

Run `sh ./setup` from the checkout to fetch and verify the required detector. Set `SPEEDCAM_MODELS` to use an external directory.

- detect.onnx, the compatible sign detector. The deployed file matches [SudoSpeed's upstream detector](https://github.com/SudoQui/SudoSpeed/blob/c794150081509a7c8c86611057f3ebba63ff392e/detect.onnx). Verify the downloaded file against SHA-256 8ecde4b29fa9a0b99c685f28e8198f7f7c8a98a10e0fda9cd221c9a631dae866.
- led-templates.npz and ambiguous-sixty.npy, the deployed high-resolution LED reader assets. When these are absent the preview uses its existing crop reader and reports that the specialised fallback is unavailable.

Both LED assets are included under the [project MIT license](../LICENSE). They are the copies used on the deployed Pi. If you set SPEEDCAM_MODELS, copy both files to that directory to enable the fallback. Their SHA-256 checksums are listed below.

- led-templates.npz — 8bb00d0e7affc6a1bfdf2f5619ca8fd00230bd4368c8a91748cb81b665b6afef
- ambiguous-sixty.npy — 7b6cae5a4d1b75a67e7f0ef045aaf5f79f538475097f3fe7c2cade6943bf0f0b
