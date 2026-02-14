from django.urls import path

from . import views

app_name = "ai"

urlpatterns = [
    path("fixtures/<int:fixture_id>/ask", views.fixture_ask, name="fixture_ask"),
]
