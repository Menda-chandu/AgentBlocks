"""Tests for config settings."""

import pytest
from unittest.mock import patch

from agentblocks.config.settings import HealSettings, AppSettings


class TestHealSettings:
    def test_defaults(self):
        s = HealSettings()
        assert s.provider == "ollama"
        assert s.model == "llama3.1:8b"
        assert s.monitor.sensitivity == "medium"
        assert s.repair.create_backups is True


class TestAppSettings:
    def test_defaults(self):
        s = AppSettings()
        assert s.heal.provider == "ollama"
        assert s.heal.model == "llama3.1:8b"
        assert s.heal.monitor.sensitivity == "medium"
        assert s.heal.repair.create_backups is True

    def test_save_and_load(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        with patch("agentblocks.config.settings.CONFIG_PATH", config_path), \
             patch("agentblocks.config.settings.AB_DIR", tmp_path):
            s = AppSettings()
            s.heal.provider = "groq"
            s.heal.model = "llama-3.1-8b-instant"
            s.heal.groq_api_key = "test"
            s.save()
            assert config_path.exists()

            loaded = AppSettings.load()
            assert loaded.heal.provider == "groq"
            assert loaded.heal.model == "llama-3.1-8b-instant"

    def test_load_missing_file(self, tmp_path):
        with patch("agentblocks.config.settings.CONFIG_PATH", tmp_path / "nope.yaml"):
            s = AppSettings.load()
            assert s.heal.provider == "ollama"  # defaults
