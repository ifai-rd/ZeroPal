"""新手常见坑：记事本存的带 BOM 的 toml 也能读；自己设了 HF_ENDPOINT 不被改。"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "companion"))
from spiritpal.config import ensure_hf_mirror, load_toml  # noqa: E402

with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "config.local.toml"
    p.write_bytes("﻿[llm]\nmodel = \"qwen3.5:4b\"\n".encode("utf-8"))
    assert load_toml(p) == {"llm": {"model": "qwen3.5:4b"}}

os.environ["HF_ENDPOINT"] = "https://example.invalid"
assert ensure_hf_mirror() == "https://example.invalid"
print("test_config_robust OK")
