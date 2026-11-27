import importlib

from agent import config


def test_empty_env_values_fall_back_to_defaults(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_MODEL", "")
    monkeypatch.setenv("CLAIMS_TODAY", "")
    importlib.reload(config)
    assert config.MODEL == "claude-sonnet-5-5"
    assert config.TODAY == "2026-11-24"


def test_env_values_override_defaults(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-opus-5-5")
    importlib.reload(config)
    assert config.MODEL == "claude-opus-5-5"