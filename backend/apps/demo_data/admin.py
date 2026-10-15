from django.contrib import admin

from apps.demo_data.models import SeedBatch, SeedRecord


class ReadOnlySeedAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        # Deleting the ledger would lose ownership, not clean up the data.
        return False


@admin.register(SeedBatch)
class SeedBatchAdmin(ReadOnlySeedAdmin):
    list_display = ("label", "created_at", "completed_at", "cleaned_at")
    search_fields = ("label",)


@admin.register(SeedRecord)
class SeedRecordAdmin(ReadOnlySeedAdmin):
    list_display = ("batch", "content_type", "object_id")
    list_filter = ("batch", "content_type")
    search_fields = ("object_id", "batch__label")
