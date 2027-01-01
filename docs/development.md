# Development

```sh
pip install -e .[dev]
python -m tools.generate    # after a change to retrochipformat/data
pytest -n auto --dist=worksteal --cov=retrochipformat
black . && pylint retrochipformat tests tools && pysayme check --behaviour
cargo fmt && cargo clippy --all-targets -- -D warnings && cargo test
```

`tools/generate.py` writes the Rust modules. A test and CI fail when they are out
of date. A new format also needs its `pub mod` in `src/lib.rs`.

A layout states where bytes are. Encodings, such as TAP's durations, and the
handling of damaged files belong in the format's module.

Publishing a GitHub release tagged `v<version>` uploads that version to PyPI.
