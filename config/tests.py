import os
from pathlib import Path
import subprocess
import sys

from django.test import SimpleTestCase


class SecretKeyConfigurationTests(SimpleTestCase):
    def load_settings(self, key):
        env = os.environ.copy()
        env.pop("DJANGO_SECRET_KEY", None)
        if key is not None:
            env["DJANGO_SECRET_KEY"] = key
        # Ignore the developer's local .env when checking missing configuration.
        return subprocess.run(
            [sys.executable, "-c",
             "from unittest.mock import patch; "
             "import runpy; "
             "patch('dotenv.load_dotenv').start(); "
             "settings = runpy.run_path('config/settings.py'); "
             "assert settings['SECRET_KEY'] == 'test-private-key'"],
            cwd=Path(__file__).resolve().parent.parent,
            env=env, capture_output=True, text=True,
        )

    def test_missing_or_blank_secret_stops_startup(self):
        for key in (None, "", "   "):
            with self.subTest(key=key):
                result = self.load_settings(key)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Set DJANGO_SECRET_KEY", result.stderr)

    def test_secret_can_be_supplied_by_environment(self):
        result = self.load_settings("test-private-key")
        self.assertEqual(result.returncode, 0, result.stderr)


class DeploymentSettingsTests(SimpleTestCase):
    def run_settings(self, extra_env, check):
        env = os.environ.copy()
        env["DJANGO_SECRET_KEY"] = "test-private-key"
        env.pop("DJANGO_CSRF_TRUSTED_ORIGINS", None)
        env.pop("DJANGO_STATIC_ROOT", None)
        env.update(extra_env)
        return subprocess.run(
            [sys.executable, "-c",
             "from unittest.mock import patch; "
             "import runpy; "
             "patch('dotenv.load_dotenv').start(); "
             "settings = runpy.run_path('config/settings.py'); "
             + check],
            cwd=Path(__file__).resolve().parent.parent,
            env=env, capture_output=True, text=True,
        )

    def test_csrf_trusted_origins_default_empty(self):
        result = self.run_settings({}, "assert settings['CSRF_TRUSTED_ORIGINS'] == []")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_csrf_trusted_origins_from_environment(self):
        result = self.run_settings(
            {"DJANGO_CSRF_TRUSTED_ORIGINS": "https://a.example, https://b.example"},
            "assert settings['CSRF_TRUSTED_ORIGINS'] == ['https://a.example', 'https://b.example']",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_static_root_defaults_inside_project(self):
        result = self.run_settings(
            {}, "assert settings['STATIC_ROOT'] == settings['BASE_DIR'] / 'staticfiles'"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
