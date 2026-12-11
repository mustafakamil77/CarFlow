from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from accounts.testing import with_groups
from fleet.models import Car
from pending_requests.models import PendingMaintenanceReport


class DashboardTests(TestCase):
    def setUp(self):
        cache.clear()
        self.manager = with_groups(get_user_model().objects.create_user("boss", password="x"), "Manager")

    def test_manager_sees_arabic_dashboard_with_figures(self):
        Car.objects.create(plate_number="ABC-1", year=2022, status="available")
        Car.objects.create(plate_number="ABC-2", year=2022, status="maintenance")
        self.client.force_login(self.manager)

        response = self.client.get(reverse("home"))

        self.assertTemplateUsed(response, "reports/dashboard.html")
        self.assertEqual(response.context["kpis"]["cars_total"], 2)
        self.assertEqual(response.context["kpis"]["available_percent"], 50)
        self.assertContains(response, "إجمالي المركبات")
        self.assertContains(response, "حالة الأسطول")
        # Status names come from the translated model choices.
        self.assertContains(response, "متاحة")
        self.assertNotContains(response, "langToggle")
        self.assertNotContains(response, "cdn.jsdelivr.net")

    def test_dashboard_in_english(self):
        self.client.force_login(self.manager)
        self.client.cookies["carflow_language"] = "en"
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Total vehicles")
        self.assertContains(response, '<html lang="en" dir="ltr">')

    def test_untrusted_text_cannot_break_out_of_the_page_data(self):
        car = Car.objects.create(plate_number="</script><b>x", year=2022)
        PendingMaintenanceReport.objects.create(car=car, title="</script><script>alert(1)</script>")
        self.client.force_login(self.manager)

        html = self.client.get(reverse("home")).content.decode()

        self.assertNotIn("</script><script>alert(1)", html)
        self.assertNotIn("</script><b>x", html)

    def test_other_users_get_the_start_page(self):
        user = get_user_model().objects.create_user("driver", password="x", first_name="سالم")
        self.client.force_login(user)

        response = self.client.get(reverse("home"))

        self.assertTemplateUsed(response, "reports/home.html")
        self.assertNotIn("kpis", response.context)
        self.assertContains(response, "مرحباً، سالم")
