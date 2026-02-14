from django.db import models


class CuratedTopGame(models.Model):
    """Admin-curated top game for the home page."""

    fixture_id = models.PositiveBigIntegerField(unique=True, help_text="SportMonks fixture ID")
    priority = models.PositiveIntegerField(default=0, help_text="Lower = higher priority")
    note = models.CharField(max_length=255, blank=True, help_text="Internal note (e.g. 'Derby match')")
    starts_at = models.DateTimeField(help_text="Kickoff time")
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["priority", "starts_at"]
        verbose_name = "Curated Top Game"
        verbose_name_plural = "Curated Top Games"

    def __str__(self):
        return f"Fixture #{self.fixture_id} (pri={self.priority})"


class UserPreference(models.Model):
    """Optional user preferences for stat display defaults."""

    session_key = models.CharField(max_length=64, unique=True)
    last_x = models.PositiveIntegerField(default=10)
    default_stat = models.CharField(max_length=50, default="overview")
    default_home_away = models.CharField(max_length=10, default="all")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Prefs: {self.session_key}"
