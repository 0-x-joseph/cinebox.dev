def lock_user_pair(user_a, user_b):
    user_model = type(user_a)
    list(
        user_model.objects.filter(pk__in=[user_a.pk, user_b.pk])
        .order_by("pk")
        .select_for_update()
        .values_list("pk", flat=True)
    )
