from django.contrib.auth import get_user_model
from django.db.models import Q
from django.db.models.signals import post_delete, post_save, pre_delete, pre_save
from django.dispatch import receiver

from apps.chat.models import Conversation, ConversationParticipant
from apps.chat.services import ChatService, ConversationAccessService


@receiver(
    pre_save, sender=ConversationParticipant, dispatch_uid="chat.previous_membership"
)
def previous_membership(sender, instance, raw=False, **kwargs):
    if raw or not instance.pk:
        return
    previous = (
        sender.objects.filter(pk=instance.pk)
        .values("conversation_id", "user_id")
        .first()
    )
    if previous and (previous["conversation_id"], previous["user_id"]) != (
        instance.conversation_id,
        instance.user_id,
    ):
        ConversationAccessService.invalidate(
            previous["conversation_id"], user_ids=[previous["user_id"]]
        )


@receiver(
    post_save, sender=ConversationParticipant, dispatch_uid="chat.membership_saved"
)
@receiver(
    post_delete, sender=ConversationParticipant, dispatch_uid="chat.membership_deleted"
)
def membership_changed(sender, instance, raw=False, **kwargs):
    if not raw:
        ConversationAccessService.invalidate(
            instance.conversation_id, user_ids=[instance.user_id]
        )


@receiver(pre_delete, sender=Conversation, dispatch_uid="chat.conversation_deleted")
def conversation_deleted(sender, instance, **kwargs):
    ChatService.invalidate_conversations([instance.pk])


@receiver(pre_delete, sender=get_user_model(), dispatch_uid="chat.user_deleted")
def user_deleted(sender, instance, **kwargs):
    ids = (
        Conversation.objects.filter(
            Q(participants__user=instance)
            | Q(messages__sender=instance)
            | Q(created_by=instance)
        )
        .values_list("pk", flat=True)
        .distinct()
    )
    ChatService.invalidate_conversations(list(ids), user_ids=[instance.pk])
