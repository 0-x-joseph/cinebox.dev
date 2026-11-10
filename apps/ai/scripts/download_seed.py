#!/usr/bin/env python3
"""
Downloads the CineBox AI full catalog database seed from GitHub Releases.

Supports both:
  1. Public repository access (anonymous HTTP direct download).
  2. Private repository access via:
     - GITHUB_TOKEN or GH_TOKEN environment variable (or --token).
     - GitHub CLI (gh release download).
     Strips Authorization headers before redirecting to signed storage URLs.
  3. Offline cache hit detection via SHA-256 verification.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from typing import Optional, Tuple

DEFAULT_REPO = os.getenv("SEED_REPO", "bneayoub/ft_transcendence")
DEFAULT_TAG = os.getenv("SEED_TAG", "ai-seed-v2")
DEFAULT_ASSET_NAME = os.getenv("SEED_ASSET_NAME", "cinebox_seed_full.sql.gz")
DEFAULT_SHA256 = os.getenv(
    "SEED_FULL_SHA256",
    "a75af1078baf1f9bc2ae5a8e754252469bc1fa02ff7bd1996efcf0db0dcd3e79",
)
DEFAULT_DEST = os.getenv("SEED_DEST", "data/seed-full/cinebox_seed_full.sql.gz")


# -----------------------------------------------------------------------
# Redirect handling
# -----------------------------------------------------------------------

class AuthStrippingRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Redirect handler that strips Authorization headers on cross-host or signed storage redirects."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Strip credentials when following a cross-host or signed redirect."""
        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is not None:
            req_host = urllib.parse.urlsplit(req.get_full_url()).netloc
            new_host = urllib.parse.urlsplit(newurl).netloc
            # If redirecting to another host (e.g. api.github.com -> S3) or signed URL, strip auth
            if req_host != new_host or "X-Amz-" in newurl or "Signature=" in newurl:
                for h in ["Authorization", "authorization"]:
                    new_req.headers.pop(h, None)
                    new_req.unredirected_hdrs.pop(h, None)
        return new_req


# -----------------------------------------------------------------------
# Download helpers
# -----------------------------------------------------------------------

def compute_file_sha256(file_path: str, block_size: int = 1024 * 1024) -> str:
    """Computes SHA-256 checksum of a local file."""
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(block_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest().lower()


def check_cache(dest_path: str, expected_sha256: str) -> bool:
    """Returns True if the destination file exists and matches the expected SHA-256."""
    if not os.path.isfile(dest_path):
        return False
    actual_hash = compute_file_sha256(dest_path)
    return actual_hash.lower() == expected_sha256.lower()


def stream_download(
    url: str,
    dest_path: str,
    headers: Optional[dict] = None,
    expected_sha256: Optional[str] = None,
    opener: Optional[urllib.request.OpenerDirector] = None,
) -> Tuple[int, str]:
    """Streams download from URL to dest_path.tmp, verifies SHA-256, and atomic renames to dest_path."""
    req_headers = {"User-Agent": "CineBox-SeedDownload/1.0"}
    if headers:
        req_headers.update(headers)

    req = urllib.request.Request(url, headers=req_headers)
    target_dir = os.path.dirname(os.path.abspath(dest_path))
    os.makedirs(target_dir, exist_ok=True)
    tmp_path = dest_path + ".tmp"

    call_open = opener.open if opener else urllib.request.urlopen  # nosec B310
    hasher = hashlib.sha256()
    bytes_downloaded = 0

    try:
        with call_open(req) as resp:
            content_length = int(resp.headers.get("Content-Length", 0))
            if content_length > 0:
                print(f"Downloading {os.path.basename(dest_path)} ({content_length / (1024 * 1024):.1f} MB)...")
            else:
                print(f"Downloading {os.path.basename(dest_path)}...")

            with open(tmp_path, "wb") as f:
                while True:
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    hasher.update(chunk)
                    bytes_downloaded += len(chunk)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise

    actual_sha256 = hasher.hexdigest().lower()
    if expected_sha256 and actual_sha256 != expected_sha256.lower():
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise ValueError(
            f"SHA-256 checksum mismatch!\n"
            f"  Expected: {expected_sha256.lower()}\n"
            f"  Received: {actual_sha256}\n"
            f"Temporary download removed."
        )

    os.replace(tmp_path, dest_path)
    return bytes_downloaded, actual_sha256


def download_public(
    public_url: str,
    dest_path: str,
    expected_sha256: str,
) -> bool:
    """Attempts direct download without credentials (works for public repositories)."""
    try:
        bytes_dl, sha = stream_download(
            url=public_url,
            dest_path=dest_path,
            expected_sha256=expected_sha256,
        )
        print(f"Successfully downloaded {dest_path} ({bytes_dl / (1024 * 1024):.1f} MB, SHA-256 verified).")
        return True
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            return False
        raise


def download_private_api(
    repo: str,
    tag: str,
    asset_name: str,
    token: str,
    dest_path: str,
    expected_sha256: str,
    api_base: str = "https://api.github.com",
) -> bool:
    """Downloads release asset via GitHub API using token authentication and redirect handling."""
    api_release_url = f"{api_base}/repos/{repo}/releases/tags/{tag}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "CineBox-SeedDownload/1.0",
    }

    req = urllib.request.Request(api_release_url, headers=headers)
    with urllib.request.urlopen(req) as resp:  # nosec B310
        release_data = json.loads(resp.read().decode())

    asset = next((a for a in release_data.get("assets", []) if a.get("name") == asset_name), None)
    if not asset:
        print(f"Error: Asset '{asset_name}' not found in release '{tag}'.", file=sys.stderr)
        return False

    asset_download_url = asset["url"]
    dl_headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/octet-stream",
        "User-Agent": "CineBox-SeedDownload/1.0",
    }

    opener = urllib.request.build_opener(AuthStrippingRedirectHandler())
    bytes_dl, sha = stream_download(
        url=asset_download_url,
        dest_path=dest_path,
        headers=dl_headers,
        expected_sha256=expected_sha256,
        opener=opener,
    )
    print(f"Successfully downloaded {dest_path} ({bytes_dl / (1024 * 1024):.1f} MB, SHA-256 verified).")
    return True


def download_with_gh_cli(
    repo: str,
    tag: str,
    asset_name: str,
    dest_path: str,
    expected_sha256: str,
) -> bool:
    """Attempts download using the GitHub CLI (gh release download)."""
    if not shutil.which("gh"):
        return False

    dest_dir = os.path.dirname(os.path.abspath(dest_path))
    os.makedirs(dest_dir, exist_ok=True)
    cmd = [
        "gh",
        "release",
        "download",
        tag,
        "-p",
        asset_name,
        "-D",
        dest_dir,
        "-R",
        repo,
        "--clobber",
    ]

    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if proc.returncode != 0:
            return False

        # Verify checksum of downloaded file
        actual_hash = compute_file_sha256(dest_path)
        if actual_hash != expected_sha256.lower():
            if os.path.exists(dest_path):
                os.remove(dest_path)
            print(
                f"Error: gh download checksum mismatch! Expected {expected_sha256}, got {actual_hash}",
                file=sys.stderr,
            )
            return False

        print(f"Successfully downloaded {dest_path} via GitHub CLI (SHA-256 verified).")
        return True
    except Exception:
        return False


def print_auth_instructions(repo: str) -> None:
    """Displays user-friendly troubleshooting instructions when private download lacks authentication."""
    print(
        f"\nError: Unable to download release asset from private repository '{repo}'.\n"
        f"\n"
        f"To download the full catalog seed while the repository is private, please authenticate using ONE of the following methods:\n"
        f"\n"
        f"  1. (Recommended) GitHub CLI:\n"
        f"     gh auth login\n"
        f"     make seed-download\n"
        f"\n"
        f"  2. Personal Access Token:\n"
        f"     export GITHUB_TOKEN=your_token_here\n"
        f"     make seed-download\n"
        f"\n"
        f"Note: Once the repository is made public, 'make seed-download' will work automatically with no authentication required.\n",
        file=sys.stderr,
    )


def download_seed(
    repo: str = DEFAULT_REPO,
    tag: str = DEFAULT_TAG,
    asset_name: str = DEFAULT_ASSET_NAME,
    expected_sha256: str = DEFAULT_SHA256,
    dest_path: str = DEFAULT_DEST,
    url_override: Optional[str] = None,
    token: Optional[str] = None,
    skip_cache: bool = False,
    api_base: str = "https://api.github.com",
) -> int:
    """Main orchestration function for seed download."""
    # 1. Cache hit check
    if not skip_cache and check_cache(dest_path, expected_sha256):
        print(f"Cache hit: {dest_path} already exists and SHA-256 matches expected checksum.")
        return 0

    # 2. Try public direct download
    public_url = url_override or f"https://github.com/{repo}/releases/download/{tag}/{asset_name}"
    print(f"Attempting download from release {tag}...")
    try:
        if download_public(public_url, dest_path, expected_sha256):
            return 0
    except Exception as e:
        print(f"Public download error: {e}", file=sys.stderr)

    # 3. If public failed, check for token (env vars or CLI flag)
    active_token = token or os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN")
    if active_token:
        print("Using GitHub token for private release download...")
        try:
            if download_private_api(
                repo=repo,
                tag=tag,
                asset_name=asset_name,
                token=active_token,
                dest_path=dest_path,
                expected_sha256=expected_sha256,
                api_base=api_base,
            ):
                return 0
        except Exception as e:
            print(f"Authenticated API download failed: {e}", file=sys.stderr)

    # 4. Try GitHub CLI fallback
    if download_with_gh_cli(repo, tag, asset_name, dest_path, expected_sha256):
        return 0

    # 5. All options failed -> output instructions
    print_auth_instructions(repo)
    return 1


# -----------------------------------------------------------------------
# Entry point
# -----------------------------------------------------------------------

def main() -> None:
    """Run the seed-download CLI."""
    parser = argparse.ArgumentParser(
        description="Download CineBox AI full catalog database seed from GitHub Releases."
    )
    parser.add_argument("--repo", default=DEFAULT_REPO, help=f"GitHub repository (default: {DEFAULT_REPO})")
    parser.add_argument("--tag", default=DEFAULT_TAG, help=f"Release tag (default: {DEFAULT_TAG})")
    parser.add_argument("--asset", default=DEFAULT_ASSET_NAME, help=f"Asset name (default: {DEFAULT_ASSET_NAME})")
    parser.add_argument(
        "--sha256",
        default=DEFAULT_SHA256,
        help=f"Expected SHA-256 checksum (default: {DEFAULT_SHA256})",
    )
    parser.add_argument("--dest", default=DEFAULT_DEST, help=f"Destination path (default: {DEFAULT_DEST})")
    parser.add_argument(
        "--url",
        default=os.getenv("SEED_FULL_URL"),
        help="Direct URL override for seed download (default: SEED_FULL_URL or constructed from tag/asset)",
    )
    parser.add_argument(
        "--token",
        default=None,
        help="GitHub token (default: GITHUB_TOKEN or GH_TOKEN environment variable)",
    )
    parser.add_argument("--skip-cache", action="store_true", help="Force re-download even if valid cache exists")

    args = parser.parse_args()

    exit_code = download_seed(
        repo=args.repo,
        tag=args.tag,
        asset_name=args.asset,
        expected_sha256=args.sha256,
        dest_path=args.dest,
        url_override=args.url,
        token=args.token,
        skip_cache=args.skip_cache,
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
