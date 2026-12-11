import importlib.util
import unittest
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.template import Context, Template
from django.test import TestCase
from django.utils import formats, translation

from accounts.testing import with_groups

TOOLS_I18N = Path(settings.BASE_DIR) / "tools" / "i18n.py"


class LanguageTests(TestCase):
    def setUp(self):
        self.user = with_groups(
            get_user_model().objects.create_user("lang-admin", password="pw"), "Admin"
        )
        self.client.force_login(self.user)

    def test_arabic_is_default_and_rtl(self):
        response = self.client.get("/")
        self.assertContains(response, '<html lang="ar" dir="rtl">')

    def test_switch_to_english_sets_cookie_and_ltr(self):
        response = self.client.post("/i18n/setlang/", {"language": "en", "next": "/"})
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "en")

        response = self.client.get("/")
        self.assertContains(response, '<html lang="en" dir="ltr">')

    def test_language_switch_works_before_login(self):
        self.client.logout()
        response = self.client.post("/i18n/setlang/", {"language": "en", "next": "/accounts/login/"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "en")


class ArabicFormatTests(TestCase):
    """Arabic pages use Western separators so values stay valid in inputs and JS."""

    def test_numbers_use_western_separators(self):
        with translation.override("ar"):
            self.assertEqual(formats.number_format(1234.5, decimal_pos=1, force_grouping=True), "1,234.5")
            rendered = Template("{{ value }}").render(Context({"value": 12.75}))
            self.assertEqual(rendered, "12.75")


@unittest.skipUnless(importlib.util.find_spec("polib"), "polib not installed (requirements-dev.txt)")
class CatalogTests(TestCase):
    def test_every_message_is_translated(self):
        spec = importlib.util.spec_from_file_location("carflow_i18n_tool", TOOLS_I18N)
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        missing = [entry.msgid for entry in tool.untranslated()]
        self.assertEqual(missing, [], "Run: python tools/i18n.py extract, translate, then compile")
