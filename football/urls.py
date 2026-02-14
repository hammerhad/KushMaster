from django.urls import path

from . import views

app_name = "football"

urlpatterns = [
    path("", views.home, name="home"),
    path("leagues/<int:league_id>/", views.league_detail, name="league_detail"),
    path("fixtures/<int:fixture_id>/", views.fixture_detail, name="fixture_detail"),
    # HTMX partials
    path("htmx/fixtures/", views.htmx_fixtures, name="htmx_fixtures"),
    path("htmx/league-stats/<int:league_id>/", views.htmx_league_stats, name="htmx_league_stats"),
    path(
        "htmx/fixture-stats/<int:fixture_id>/",
        views.htmx_fixture_stats,
        name="htmx_fixture_stats",
    ),
]
