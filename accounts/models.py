from django.db import models
from django.utils.translation import get_language


class Region(models.Model):
    code = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=64, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Department(models.Model):
    code = models.CharField(max_length=32, unique=True)
    name_ar = models.CharField(max_length=64)
    name_en = models.CharField(max_length=64, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name_ar"]

    @property
    def display_name(self):
        """The name in the active language, falling back to Arabic, then the code."""
        if get_language() == "en" and self.name_en:
            return self.name_en
        return self.name_ar or self.name_en or self.code

    def __str__(self):
        return self.display_name
