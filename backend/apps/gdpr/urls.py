from django.urls import path

from apps.gdpr import views

urlpatterns = [
    path("", views.export_collection, name="gdpr-export-collection"),
    path("<uuid:pk>/download/", views.export_download, name="gdpr-export-download"),
    path("<uuid:pk>/link/", views.export_link, name="gdpr-export-link"),
    path("<uuid:pk>/revoke/", views.export_revoke, name="gdpr-export-revoke"),
    path("<uuid:pk>/", views.export_detail, name="gdpr-export-detail"),
]
