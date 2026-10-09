"""Create the storage bucket and apply its public-read policy.

Usage::

    python manage.py bootstrap_bucket_policy
    python manage.py bootstrap_bucket_policy --dry-run

"""

import json

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from django.conf import settings
from django.core.management.base import BaseCommand

PUBLIC_PREFIXES = ("avatars", "static")


def build_policy(bucket, prefixes=PUBLIC_PREFIXES):
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "PublicReadAssets",
                "Effect": "Allow",
                "Principal": "*",
                "Action": ["s3:GetObject"],
                "Resource": [f"arn:aws:s3:::{bucket}/{p}/*" for p in prefixes],
            }
        ],
    }


def normalise(policy):
    """Canonicalise a policy document for comparison."""
    if policy is None:
        return None
    out = {"Version": policy.get("Version"), "Statement": []}
    for st in policy.get("Statement", []):
        action = st.get("Action")
        resource = st.get("Resource")
        out["Statement"].append(
            {
                "Sid": st.get("Sid"),
                "Effect": st.get("Effect"),
                "Principal": st.get("Principal"),
                "Action": sorted(action if isinstance(action, list) else [action]),
                "Resource": sorted(
                    resource if isinstance(resource, list) else [resource]
                ),
            }
        )
    return out


class Command(BaseCommand):
    help = (
        "Ensure the object bucket exists and grants anonymous reads on public prefixes."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Print the policy that would be applied and make no changes.",
        )

    def handle(self, *args, **options):
        bucket = settings.AWS_STORAGE_BUCKET_NAME
        client = boto3.client(
            "s3",
            endpoint_url=settings.AWS_S3_ENDPOINT_URL,
            region_name=settings.AWS_S3_REGION_NAME,
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
            ),
        )

        policy = build_policy(bucket)
        if options["dry_run"]:
            self.stdout.write(json.dumps(policy, indent=2))
            return

        try:
            client.head_bucket(Bucket=bucket)
            self.stdout.write(f"bucket {bucket!r} exists")
        except Exception:
            client.create_bucket(Bucket=bucket)
            self.stdout.write(self.style.SUCCESS(f"created bucket {bucket!r}"))

        try:
            current = json.loads(client.get_bucket_policy(Bucket=bucket)["Policy"])
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") != "NoSuchBucketPolicy":
                raise
            current = None

        if normalise(current) == normalise(policy):
            self.stdout.write("bucket policy already up to date")
            return

        client.put_bucket_policy(Bucket=bucket, Policy=json.dumps(policy))
        self.stdout.write(
            self.style.SUCCESS(
                f"applied public-read policy for: {', '.join(PUBLIC_PREFIXES)}"
            )
        )
        self.stdout.write(
            "NOTE: gdpr-private-data/ is deliberately NOT public. It is reachable "
            "only via a presigned URL or the authenticated download endpoint."
        )
