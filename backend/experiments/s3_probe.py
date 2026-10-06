"""Hands-on probe for the SeaweedFS instance. Run from the host:

    .venv/bin/python experiments/s3_probe.py            # everything
    .venv/bin/python experiments/s3_probe.py E2 E5      # selected steps

Each step prints what it did and what came back. Nothing here is imported by the
application — it exists so the storage behaviour is observed rather than assumed.
"""

import hashlib
import io
import logging
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")

import django  # noqa: E402
from django.conf import settings as dj_settings  # noqa: E402

dj_settings.LOGGING_CONFIG = None
logging.disable(logging.CRITICAL)
django.setup()

import boto3  # noqa: E402
from botocore.config import Config  # noqa: E402
from botocore.exceptions import ClientError  # noqa: E402
from PIL import Image  # noqa: E402

ENDPOINT = os.environ.get("SEAWEEDFS_ENDPOINT_URL", "http://localhost:8333")
FILER = os.environ.get("SEAWEEDFS_FILER_URL", "http://localhost:8888")
# SeaweedFS stores each bucket as a collection at /buckets/<name>/, so the
# filer path is not the object key path. Getting this wrong returns 404,
# which looks exactly like "denied" and is easy to misread.
FILER_ROOT = FILER + "/buckets/"
BUCKET = os.environ.get("SEAWEEDFS_BUCKET", "cinebox-media")
KEY = os.environ.get("SEAWEEDFS_ACCESS_KEY", "cinebox")
SECRET = os.environ.get("SEAWEEDFS_SECRET_KEY", "change-me")

RESULT = "  {:<44} {}"


def client(creds=True):
    cfg = Config(
        signature_version="s3v4",
        s3={"addressing_style": "path"},
        retries={"max_attempts": 1},
    )
    if not creds:
        return boto3.client(
            "s3",
            endpoint_url=ENDPOINT,
            region_name="us-east-1",
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )
    return boto3.client(
        "s3",
        endpoint_url=ENDPOINT,
        region_name="us-east-1",
        aws_access_key_id=KEY,
        aws_secret_access_key=SECRET,
        config=cfg,
    )


def anon_http(path):
    import urllib.error
    import urllib.request

    req = urllib.request.Request(ENDPOINT + path)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, len(r.read())
    except urllib.error.HTTPError as e:
        return e.code, 0
    except Exception as e:
        return type(e).__name__, 0


def png_bytes(size=(64, 64), color=(200, 40, 40)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def ensure_bucket(s3):
    try:
        s3.head_bucket(Bucket=BUCKET)
        return "already exists"
    except ClientError:
        s3.create_bucket(Bucket=BUCKET)
        return "created"


def step_e1():
    print("\nE1  is the gateway answering?")
    s3 = client()
    print(RESULT.format("list_buckets with credentials", [b["Name"] for b in s3.list_buckets()["Buckets"]]))
    print(RESULT.format("gateway version banner", anon_http("/")[:1]))


def step_e2():
    print("\nE2  does anonymous access get DENIED?  (the big unknown)")
    s3 = client(creds=False)
    try:
        s3.list_objects_v2(Bucket=BUCKET)
        print(RESULT.format("anonymous list_objects_v2", "ALLOWED  <-- open bucket"))
    except ClientError as e:
        print(RESULT.format("anonymous list_objects_v2", f"denied ({e.response['Error']['Code']})"))
    print(RESULT.format("anonymous HTTP GET / (root)", anon_http("/")))


def step_e3():
    print("\nE3  upload an export-like object, no ACL")
    s3 = client()
    body = b"pretend this is a GDPR export zip"
    s3.put_object(Bucket=BUCKET, Key="exports/probe/data.txt", Body=body)
    print(RESULT.format("put exports/probe/data.txt", f"{len(body)} bytes, default ACL"))


def step_e4():
    print("\nE4  can the FILER serve that private object anonymously?")
    import urllib.error
    import urllib.request

    url = f"{FILER_ROOT}{BUCKET}/exports/probe/data.txt"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            print(RESULT.format("GET filer /exports/probe/data.txt", f"{r.status} LEAKED"))
    except urllib.error.HTTPError as e:
        print(RESULT.format("GET filer /exports/probe/data.txt", f"{e.code} refused"))
    print("    ^ if this ever returns 200, a broad /media/ nginx proxy would")
    print("      hand out private exports. Keep any proxy prefix-scoped.")


def step_e5():
    print("\nE5  upload an avatar with ACL public-read")
    s3 = client()
    body = png_bytes()
    s3.put_object(
        Bucket=BUCKET,
        Key="avatars/probe/avatar.png",
        Body=body,
        ACL="public-read",
        ContentType="image/png",
    )
    print(RESULT.format("put avatars/probe/avatar.png", f"{len(body)} bytes, public-read"))

    import urllib.error
    import urllib.request

    for label, url in (
        ("via S3 gateway", f"{ENDPOINT}/{BUCKET}/avatars/probe/avatar.png"),
        ("via filer", f"{FILER_ROOT}{BUCKET}/avatars/probe/avatar.png"),
    ):
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                print(RESULT.format(f"anonymous GET {label}", f"{r.status} {len(r.read())} bytes"))
        except urllib.error.HTTPError as e:
            print(RESULT.format(f"anonymous GET {label}", f"{e.code} refused"))


def step_e5b():
    print("\nE5b the `policies` array in s3.json did NOT open anonymous reads (E5).")
    print("     Applying a real bucket policy via put_bucket_policy instead:")
    import json as _json
    s3 = client()
    policy = {
        "Version": "2012-10-17",
        "Statement": [{
            "Sid": "PublicReadAssets",
            "Effect": "Allow",
            "Principal": "*",
            "Action": ["s3:GetObject"],
            "Resource": [f"arn:aws:s3:::{BUCKET}/avatars/*",
                         f"arn:aws:s3:::{BUCKET}/static/*"],
        }],
    }
    s3.put_bucket_policy(Bucket=BUCKET, Policy=_json.dumps(policy))
    print(RESULT.format("put_bucket_policy", "applied"))
    print("    ^ this has to be an idempotent bootstrap step, not baked config")


def step_e6():
    print("\nE6  BLOCKING: anonymous S3 GET on avatars/, static/, and exports/")
    s3 = client()
    s3.put_object(Bucket=BUCKET, Key="static/probe/app.css", Body=b"body{color:red}",
                  ACL="public-read", ContentType="text/css")
    for key in ("avatars/probe/avatar.png", "static/probe/app.css", "exports/probe/data.txt"):
        code, n = anon_http(f"/{BUCKET}/{key}")
        print(RESULT.format(f"anonymous GET /{BUCKET}/{key}", f"{code} ({n} bytes)"))
    print("    avatars/ and static/ should be 200; exports/ MUST stay 403.")


def step_e7():
    print("\nE7  presigned GET on the private export, 5s TTL")
    s3 = client()
    url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": BUCKET, "Key": "exports/probe/data.txt"},
        ExpiresIn=5,
    )
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            print(RESULT.format("presigned GET, immediately", f"{r.status} {len(r.read())} bytes"))
    except urllib.error.HTTPError as e:
        print(RESULT.format("presigned GET, immediately", f"{e.code} refused"))
    time.sleep(7)
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            print(RESULT.format("presigned GET after 7s", f"{r.status} STILL VALID"))
    except urllib.error.HTTPError as e:
        print(RESULT.format("presigned GET after 7s", f"{e.code} expired, as expected"))


def step_e8():
    print("\nE8  round-trip integrity")
    s3 = client()
    body = png_bytes(color=(10, 200, 10))
    s3.put_object(Bucket=BUCKET, Key="exports/probe/roundtrip.png", Body=body)
    got = s3.get_object(Bucket=BUCKET, Key="exports/probe/roundtrip.png")["Body"].read()
    print(RESULT.format("sha256 sent", hashlib.sha256(body).hexdigest()[:32]))
    print(RESULT.format("sha256 read back", hashlib.sha256(got).hexdigest()[:32]))
    print(RESULT.format("match", hashlib.sha256(body).digest() == hashlib.sha256(got).digest()))


def step_e9():
    print("\nE9  12 MB upload (does boto3 take the multipart path?)")
    s3 = client()
    body = b"\0" * (12 * 1024 * 1024)
    s3.put_object(Bucket=BUCKET, Key="exports/probe/large.bin", Body=body)
    head = s3.head_object(Bucket=BUCKET, Key="exports/probe/large.bin")
    print(RESULT.format("12 MB stored", f"{head['ContentLength']} bytes"))
    s3.delete_object(Bucket=BUCKET, Key="exports/probe/large.bin")


def step_e10():
    print("\nE10 what does the gateway think its access rules are?")
    s3 = client()
    try:
        print(RESULT.format("get_bucket_policy", s3.get_bucket_policy(Bucket=BUCKET)["Policy"][:60]))
    except ClientError as e:
        print(RESULT.format("get_bucket_policy", f"{e.response['Error']['Code']} (none set)"))
    n = s3.get_object(Bucket=BUCKET, Key="avatars/probe/avatar.png")
    print(RESULT.format("ACL reported on avatar", n.get("ResponseMetadata", {}).get("HTTPHeaders", {}).get("x-amz-acl", "(none)")))


def step_e11():
    print("\nE11 delete + replace")
    s3 = client()
    s3.put_object(Bucket=BUCKET, Key="avatars/probe/replace.png", Body=png_bytes(color=(1, 2, 3)))
    s3.delete_object(Bucket=BUCKET, Key="avatars/probe/replace.png")
    try:
        s3.get_object(Bucket=BUCKET, Key="avatars/probe/replace.png")
        print(RESULT.format("get after delete", "STILL THERE"))
    except ClientError as e:
        print(RESULT.format("get after delete", f"{e.response['Error']['Code']} gone, as expected"))


STEPS = {
    "E1": step_e1, "E2": step_e2, "E3": step_e3, "E4": step_e4, "E5": step_e5,
    "E5b": step_e5b,
    "E6": step_e6, "E7": step_e7, "E8": step_e8, "E9": step_e9, "E10": step_e10,
    "E11": step_e11,
}
ORDER = ["E1", "E2", "E3", "E4", "E5", "E5b", "E6", "E7", "E8", "E9", "E10", "E11"]

if __name__ == "__main__":
    wanted = sys.argv[1:] or ORDER
    s3 = client()
    note = ensure_bucket(s3)
    print(f"bucket {BUCKET!r}: {note}")
    print(f"endpoint {ENDPOINT}   filer {FILER}")
    for name in wanted:
        STEPS[name]()
    print("\ndone. probe objects left in the bucket under exports/probe/ and avatars/probe/.")