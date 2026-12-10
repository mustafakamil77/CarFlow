from django.contrib import admin
from .models import Region, Department


@admin.register(Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ("code", "name")
    search_fields = ("code", "name")



@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("code","name_ar","name_en")
    search_fields = ("code", "name_ar","name_en")
