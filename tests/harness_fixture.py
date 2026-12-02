"""Configuração da regressão criada de templates públicos e dados sintéticos."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from core import runtime
from core.config_io import read_object
from core.installation import seed, update_json
from main import build_cli as build


DEFAULT_READER = runtime.read_config
BROWSER_BINARIES = Path(os.environ.get("TEST_BROWSER_BINARIES", runtime.ROOT / "data/playwright"))
sandbox = TemporaryDirectory(prefix="harness-fixture-")
ROOT = Path(sandbox.name)
seed(ROOT / "config")


def read_config(name):
    return read_object(ROOT / name)


folder = ROOT / "config"
settings = read_config("config/settings.json")
settings["database_path"] = "assistant.db"
update_json(folder, "settings", settings)
providers = read_config("config/providers.json")
providers["providers"]["compatible_local"] = {
    "type": "openai_compatible", "endpoint": "http://127.0.0.1:8181/v1", "enabled": False,
}
update_json(folder, "providers", providers)
models = read_config("config/models.json")
first, second = "ollama_local/qwen3.5:9b", "ollama_local/qwen3:14b"
models["roles"].update(default=first, fast=first, vision=first, reasoning=second, coding=second)
models["aliases"] = {"9b": first, "14b": second}
models["profiles"] = {first: {"context_size": 32768, "context_budget": 8192}, second: {"context_size": 16384}}
update_json(folder, "models", models)
update_json(folder, "tools", {})
update_json(folder, "system", {"applications": {}})
update_json(folder, "sites", {"youtube": {"aliases": ["youtube"], "url": "https://www.youtube.com/",
                                          "search": ["/results", "search_query"]},
                              "google": {"aliases": ["google"], "url": "https://www.google.com/",
                                         "search": ["/search", "q"]}})
internet = read_config("config/internet.json")
internet.update(enabled=True, headless=False, browser_channel="chrome", providers=["ddgs", "wikimedia", "github"])
update_json(folder, "internet", internet)
policies = read_config("config/permissions.json")
for group in ("desktop", "internet", "documents"):
    for key in policies[group]:
        policies[group][key] = "allow"
for key in policies["browser"]:
    if key not in {"delete_profile", "submit_form"}:
        policies["browser"][key] = "allow"
policies["memory"]["read"] = "allow"
update_json(folder, "permissions", policies)


def build_cli(*args, **kwargs):
    reader = read_config if runtime.read_config is DEFAULT_READER else runtime.read_config
    with patch.object(runtime, "ROOT", ROOT), patch.object(runtime, "read_config", reader):
        return build(*args, **kwargs)
