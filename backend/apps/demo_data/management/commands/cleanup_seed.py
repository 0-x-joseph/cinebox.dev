from django.core.management.base import BaseCommand

from apps.demo_data.services import cleanup_demo


class Command(BaseCommand):
    help = "Remove a labeled demo batch, leaving real users and reused media alone."

    def add_arguments(self, parser):
        parser.add_argument("--label", default="launch-demo")
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show the batch ledger without deleting anything.",
        )
        parser.add_argument(
            "--prune-media",
            action="store_true",
            help=(
                "Also delete media created by this batch "
                "if no remaining records reference it."
            ),
        )

    def handle(self, *args, **options):
        counts, retained = cleanup_demo(
            options["label"],
            prune_media=options["prune_media"],
            dry_run=options["dry_run"],
        )
        for model, count in sorted(counts.items()):
            self.stdout.write(f"  {model}: {count}")
        if options["dry_run"]:
            self.stdout.write(
                "Dry run: ledger counts only; no data changed. "
                "Related rows may also cascade."
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(f"Cleaned batch {options['label']!r}.")
            )
            if retained:
                self.stdout.write(
                    f"Kept {len(retained)} catalog titles. "
                    "--prune-media removes only unused seed-owned titles."
                )
