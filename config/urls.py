from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


def health(_request):
    return JsonResponse({"success": True, "message": "Healthcare API is running"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger"),
    path("api/auth/", include("accounts.urls")),
    path("api/", include("clinic.urls")),
    path("api/lab/", include("lab.urls")),
    path("api/billing/", include("billing.urls")),
    path("api/admin/", include("clinic.admin_urls")),
]
