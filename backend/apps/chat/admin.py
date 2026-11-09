from django.contrib import admin
from django.db import transaction

from apps.chat.models import Conversation, ConversationParticipant, Message
from apps.chat.services import ChatService


class ConversationParticipantInline(admin.TabularInline):
    model = ConversationParticipant
    extra = 0


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("id", "kind", "name", "created_by", "created_at", "updated_at")
    list_filter = ("kind",)
    inlines = [ConversationParticipantInline]


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("id", "conversation", "sender", "created_at")
    search_fields = ("body",)

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        old_id = (
            Message.objects.filter(pk=obj.pk)
            .values_list("conversation_id", flat=True)
            .first()
            if obj.pk
            else None
        )
        super().save_model(request, obj, form, change)
        ChatService.invalidate_conversations(
            [value for value in (old_id, obj.conversation_id) if value is not None]
        )

    @transaction.atomic
    def delete_model(self, request, obj):
        conversation_id = obj.conversation_id
        super().delete_model(request, obj)
        ChatService.invalidate_conversations([conversation_id])

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        ids = list(queryset.values_list("conversation_id", flat=True).distinct())
        super().delete_queryset(request, queryset)
        ChatService.invalidate_conversations(ids)
