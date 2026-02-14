from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("football.urls")),
    path("ai/", include("ai.urls")),
]
