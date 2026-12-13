from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import SimpleTestCase, TestCase
from django.urls import reverse


def make_user(username, *groups):
    user = get_user_model().objects.create_user(username=username, password="pass-12345")
    for name in groups:
        user.groups.add(Group.objects.get_or_create(name=name)[0])
    return user


class LoginPageTests(TestCase):
    def test_login_page_is_arabic_rtl_and_uses_built_css(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('<html lang="ar" dir="rtl">', html)
        self.assertIn("css/tailwind.css", html)
        self.assertNotIn("cdn.tailwindcss.com", html)
        self.assertNotIn("googleusercontent", html)
        self.assertContains(response, "تسجيل الدخول")
        self.assertContains(response, 'autocomplete="current-password"')
        # The switch names the other language in that language.
        self.assertContains(response, '<span lang="en">English</span>', html=False)

    def test_login_page_in_english(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"
        response = self.client.get(reverse("login"))
        self.assertContains(response, '<html lang="en" dir="ltr">')
        self.assertContains(response, "Log in")

    def test_wrong_password_shows_error(self):
        make_user("someone")
        response = self.client.post(reverse("login"), {"username": "someone", "password": "wrong"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="alert"')

    def test_login_redirects_to_next(self):
        make_user("someone")
        response = self.client.post(
            reverse("login") + "?next=/fleet/cars/",
            {"username": "someone", "password": "pass-12345", "next": "/fleet/cars/"},
        )
        self.assertRedirects(response, "/fleet/cars/", fetch_redirect_response=False)


class NavigationTests(TestCase):
    def test_active_item_follows_the_url_namespace(self):
        self.client.force_login(make_user("manager", "Manager"))

        response = self.client.get(reverse("fleet:car_list"))
        self.assertEqual(response.context["nav_current"]["key"], "fleet")
        self.assertContains(response, "<title>الأسطول · CarFlow</title>", html=False)

        response = self.client.get(reverse("fleet:branch_list"))
        self.assertEqual(response.context["nav_current"]["key"], "branches")
        active = [item["key"] for item in response.context["nav_sidebar"] if item["active"]]
        self.assertEqual(active, ["branches"])

    def test_menu_respects_roles(self):
        self.client.force_login(make_user("plain"))
        response = self.client.get(reverse("home"))
        keys = [item["key"] for item in response.context["nav_sidebar"]]
        self.assertNotIn("staff", keys)
        self.assertNotIn("pending", keys)
        bottom = [item["key"] for item in response.context["nav_bottom"]]
        self.assertEqual(bottom, ["home", "fleet", "maintenance", "notifications"])

        self.client.force_login(make_user("manager", "Manager"))
        response = self.client.get(reverse("home"))
        bottom = [item["key"] for item in response.context["nav_bottom"]]
        self.assertEqual(bottom, ["home", "fleet", "maintenance", "pending"])

    def test_layout_has_drawer_bottom_bar_and_install_card(self):
        self.client.force_login(make_user("manager", "Manager"))
        response = self.client.get(reverse("home"))
        self.assertContains(response, 'id="sidebar"')
        self.assertContains(response, "data-drawer-open")
        self.assertContains(response, "data-pwa-install hidden")
        self.assertContains(response, 'aria-current="page"')
        self.assertContains(response, "تسجيل الخروج")

    def test_layout_shows_flash_messages(self):
        from django.template.loader import render_to_string
        from django.test import RequestFactory

        class Message:
            level_tag = "success"

            def __str__(self):
                return "Saved it"

        request = RequestFactory().get("/")
        request.user = make_user("manager", "Manager")
        html = render_to_string("base.html", {"messages": [Message()]}, request=request)
        self.assertIn("Saved it", html)
        self.assertIn("border-green-200", html)


class NoPlayCdnTests(TestCase):
    def test_no_template_loads_the_tailwind_play_cdn(self):
        root = Path(settings.BASE_DIR)
        offenders = [
            str(path.relative_to(root))
            for path in root.glob("**/templates/**/*.html")
            if ".venv" not in path.parts and "cdn.tailwindcss.com" in path.read_text(encoding="utf-8")
        ]
        self.assertEqual(offenders, [])


class TemplateCommentTests(SimpleTestCase):
    def test_short_comments_stay_on_one_line(self):
        # Django prints a {# ... #} comment that spans lines as page text.
        for path in settings.BASE_DIR.glob("**/templates/**/*.html"):
            if {".venv", "Lib", "staticfiles"} & set(path.parts):
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                self.assertEqual(line.count("{#"), line.count("#}"), f"{path}:{number}")
