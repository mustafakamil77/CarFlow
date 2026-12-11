import json
import re

from django.contrib.auth import get_user_model
from django.test import TestCase

from accounts.testing import with_groups


class PwaEndpointTests(TestCase):
    """Manifest, worker and offline page are public and self-contained."""

    def test_manifest_is_public_and_localised(self):
        response = self.client.get("/manifest.webmanifest")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("application/manifest+json"))
        data = json.loads(response.content)
        self.assertEqual(data["lang"], "ar")
        self.assertEqual(data["dir"], "rtl")
        self.assertEqual(data["display"], "standalone")
        self.assertEqual(data["scope"], "/")
        self.assertIn("maskable", {icon["purpose"] for icon in data["icons"]})

        self.client.cookies["carflow_language"] = "en"
        data = json.loads(self.client.get("/manifest.webmanifest").content)
        self.assertEqual((data["lang"], data["dir"]), ("en", "ltr"))
        self.assertEqual(data["name"], "CarFlow — Fleet Management")

    def test_service_worker_is_public_at_root_scope(self):
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("application/javascript"))
        self.assertEqual(response["Service-Worker-Allowed"], "/")
        self.assertEqual(response["Cache-Control"], "no-cache")
        body = response.content.decode()
        config = json.loads(re.search(r"const CONFIG = (\{.*?\});", body).group(1))
        self.assertIn("/offline/", config["precache"])
        self.assertIn("/media/", config["bypassPrefixes"])
        self.assertNotIn("{{", body)

    def test_offline_page_is_public_and_has_no_external_resources(self):
        response = self.client.get("/offline/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'dir="rtl"')
        self.assertNotRegex(response.content.decode(), r'(src|href)="https?://')

    def test_favicon_redirects_to_static(self):
        response = self.client.get("/favicon.ico")
        self.assertRedirects(response, "/static/favicon.ico", fetch_redirect_response=False, status_code=301)

    def test_pages_link_the_manifest(self):
        user = with_groups(get_user_model().objects.create_user("pwa-admin", password="pw"), "Admin")
        self.client.force_login(user)
        response = self.client.get("/")
        self.assertContains(response, 'rel="manifest" href="/manifest.webmanifest"')
        self.assertContains(response, 'data-sw-url="/sw.js"')
