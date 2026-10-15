import os
import re

from django.core.management.base import BaseCommand, CommandError

from apps.demo_data.services import batch_counts, seed_demo


class Command(BaseCommand):
    help = (
        "Populate labeled demo users, watchlists, discussions, ratings, "
        "follows and chat history."
    )

    def add_arguments(self, parser):
        parser.add_argument("--label", default="launch-demo")
        parser.add_argument("--users", type=int, default=24)
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument(
            "--password",
            default=None,
            help=(
                "Optional shared demo password; DEMO_USER_PASSWORD also works. "
                "Default: no login."
            ),
        )

    def handle(self, *args, **options):
        label = options["label"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", label):
            raise CommandError(
                "Label must be 1-32 lowercase letters, numbers, underscores or hyphens."
            )
        if not 2 <= options["users"] <= 1000:
            raise CommandError("--users must be between 2 and 1000.")
        batch, created = seed_demo(
            label,
            users=options["users"],
            seed=options["seed"],
            password=options["password"] or os.environ.get("DEMO_USER_PASSWORD"),
        )
        if not created:
            state = (
                "cleaned (will not be recreated)"
                if batch.cleaned_at
                else "already seeded"
            )
            self.stdout.write(f"Batch {label!r} {state}; no changes made.")
            return
        for model, count in sorted(batch_counts(batch).items()):
            self.stdout.write(f"  {model}: {count}")
        self.stdout.write(self.style.SUCCESS(f"Seeded batch {label!r}."))
        self.stdout.write(f"Cleanup: python manage.py cleanup_seed --label {label}")
