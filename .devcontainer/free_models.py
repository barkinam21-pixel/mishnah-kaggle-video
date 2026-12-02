"""Explicit zero-price candidate registry; no inference or automatic fallback."""
import hashlib
import tomllib

PINS = {
    "opencode/deepseek-v4.1-flash-free": "52b5ae61d0617d1125e30e7ea16328800667fe96",
    "opencode/mimo-v2.6-flash-free": "914e09d811e04db991408607ca6914e6afaf1e36",
    "opencode/nemotron-3.5-lightning-free": "f2848145930465edac0f79a54055673adbc67ca1",
}
DEFAULT = "opencode/deepseek-v4.1-flash-free"
BASE = "https://raw.githubusercontent.com/anomalyco/models.dev/dev/providers/opencode/models/"
ENDPOINT = "https://opencode.ai/inference/openai/v1"


def metadata_url(model):
    if model not in PINS:
        raise ValueError("Model not approved for evaluation")
    return BASE + model.split("/")[1] + ".toml"


def validate(model, raw, catalog):
    metadata_url(model)
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 32768:
        raise ValueError("Price metadata bound")
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if blob != PINS[model]:
        raise ValueError("Price metadata changed; manual review required")
    data = tomllib.loads(raw.decode())
    if (data.get("schema") != 2 or data.get("status") not in (None, "active")
            or data.get("cost") != {
                "text": {"input": {"price": 0, "cache": {"read": 0}},
                         "output": {"price": 0}}}
            or data.get("api", {}).get("chat-completions", {}).get("base_url") != ENDPOINT):
        raise ValueError("Zero-price endpoint not verified")
    if not isinstance(catalog, str) or model not in catalog.splitlines():
        raise ValueError("Exact free model unavailable")
    return model
