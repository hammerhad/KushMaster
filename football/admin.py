from django.contrib import admin

from .models import CuratedTopGame, UserPreference


@admin.register(CuratedTopGame)
class CuratedTopGameAdmin(admin.ModelAdmin):
    list_display = ("fixture_id", "priority", "note", "starts_at", "enabled", "updated_at")
    list_filter = ("enabled",)
    list_editable = ("priority", "enabled")
    search_fields = ("fixture_id", "note")
    ordering = ("priority", "starts_at")


@admin.register(UserPreference)
class UserPreferenceAdmin(admin.ModelAdmin):
    list_display = ("session_key", "last_x", "default_stat", "default_home_away", "updated_at")
    search_fields = ("session_key",)
