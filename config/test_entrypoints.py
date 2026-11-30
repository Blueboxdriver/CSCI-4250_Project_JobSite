"""Smoke tests for the WSGI/ASGI entry points and top-level URL routing."""
from django.test import SimpleTestCase
from django.urls import resolve, reverse


class EntryPointTests(SimpleTestCase):
    def test_wsgi_and_asgi_applications_load(self):
        from config.asgi import application as asgi_app
        from config.wsgi import application as wsgi_app
        self.assertTrue(callable(wsgi_app))
        self.assertTrue(callable(asgi_app))

    def test_top_level_routes_resolve(self):
        self.assertEqual(resolve("/").url_name, "home")
        self.assertEqual(reverse("jobs:list"), "/jobs/")
        self.assertEqual(reverse("accounts:login"), "/accounts/login/")
        self.assertEqual(reverse("admin:index"), "/admin/")
