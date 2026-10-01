from __future__ import annotations

import hashlib
import http.server
import io
import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.request
from typing import Dict, List
from unittest.mock import patch

from scripts.download_seed import (
    AuthStrippingRedirectHandler,
    check_cache,
    compute_file_sha256,
    download_seed,
    stream_download,
)


class MockReleaseHandler(http.server.BaseHTTPRequestHandler):
    """Mock HTTP handler simulating GitHub public releases, API endpoints, and storage redirects."""

    public_status: int = 404
    public_content: bytes = b"public seed content"
    asset_content: bytes = b"private seed content"
    expected_token: str = "test-secret-token"

    # Track received requests and headers for assertions
    requests_log: List[Dict[str, str]] = []

    def log_message(self, format, *args):
        # Silence standard HTTP request logging during unit tests
        pass

    def do_GET(self):
        req_entry = {
            "path": self.path,
            "headers": dict(self.headers),
        }
        self.__class__.requests_log.append(req_entry)

        # 1. Direct public release download
        if self.path.startswith("/releases/download/"):
            if self.public_status == 200:
                self.send_response(200)
                self.send_header("Content-Length", str(len(self.public_content)))
                self.send_header("Content-Type", "application/octet-stream")
                self.end_headers()
                self.wfile.write(self.public_content)
            else:
                self.send_response(self.public_status)
                self.end_headers()
            return

        # 2. GitHub API release metadata: /repos/<owner>/<repo>/releases/tags/<tag>
        if "/releases/tags/" in self.path:
            auth = self.headers.get("Authorization", "")
            if auth != f"Bearer {self.expected_token}":
                self.send_response(401)
                self.end_headers()
                return

            server_host, server_port = self.server.server_address
            response_json = {
                "tag_name": "ai-seed-v1",
                "assets": [
                    {
                        "id": 999,
                        "name": "cinebox_seed_full.sql.gz",
                        "url": f"http://{server_host}:{server_port}/api/assets/999",
                    }
                ],
            }
            body = json.dumps(response_json).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.github+json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        # 3. Asset API endpoint: redirects to storage
        if self.path == "/api/assets/999":
            auth = self.headers.get("Authorization", "")
            if auth != f"Bearer {self.expected_token}":
                self.send_response(401)
                self.end_headers()
                return

            server_host, server_port = self.server.server_address
            storage_url = f"http://{server_host}:{server_port}/storage/seed.sql.gz?X-Amz-Signature=mock123"
            self.send_response(302)
            self.send_header("Location", storage_url)
            self.end_headers()
            return

        # 4. Storage URL (e.g. AWS S3 / release-assets)
        if self.path.startswith("/storage/seed.sql.gz"):
            self.send_response(200)
            self.send_header("Content-Length", str(len(self.asset_content)))
            self.send_header("Content-Type", "application/octet-stream")
            self.end_headers()
            self.wfile.write(self.asset_content)
            return

        self.send_response(404)
        self.end_headers()


class DownloadSeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), MockReleaseHandler)
        cls.port = cls.server.server_port
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        MockReleaseHandler.requests_log = []
        MockReleaseHandler.public_status = 404
        self.temp_dir = tempfile.mkdtemp()
        self.dest_path = os.path.join(self.temp_dir, "cinebox_seed_full.sql.gz")

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_cache_hit_skips_network_download(self):
        """1. Verify cache hit: existing file with matching hash skips network request."""
        sample_bytes = b"pre-existing valid seed data"
        sample_hash = hashlib.sha256(sample_bytes).hexdigest()

        with open(self.dest_path, "wb") as f:
            f.write(sample_bytes)

        self.assertTrue(check_cache(self.dest_path, sample_hash))

        # download_seed should return 0 without any network requests
        exit_code = download_seed(
            dest_path=self.dest_path,
            expected_sha256=sample_hash,
            url_override=f"http://127.0.0.1:{self.port}/releases/download/ai-seed-v1/cinebox_seed_full.sql.gz",
        )
        self.assertEqual(exit_code, 0)
        self.assertEqual(len(MockReleaseHandler.requests_log), 0)

    def test_public_200_download(self):
        """2. Verify public 200: direct download works when release is publicly accessible."""
        content = b"publicly available seed content 45678"
        content_hash = hashlib.sha256(content).hexdigest()
        MockReleaseHandler.public_status = 200
        MockReleaseHandler.public_content = content

        public_url = f"http://127.0.0.1:{self.port}/releases/download/ai-seed-v1/cinebox_seed_full.sql.gz"
        exit_code = download_seed(
            dest_path=self.dest_path,
            expected_sha256=content_hash,
            url_override=public_url,
            skip_cache=True,
        )

        self.assertEqual(exit_code, 0)
        self.assertTrue(os.path.exists(self.dest_path))
        with open(self.dest_path, "rb") as f:
            self.assertEqual(f.read(), content)

    def test_private_api_with_token_and_redirect_header_stripping(self):
        """3. Verify private download with token and redirect header stripping."""
        content = b"private authenticated seed content 98765"
        content_hash = hashlib.sha256(content).hexdigest()
        MockReleaseHandler.public_status = 404
        MockReleaseHandler.asset_content = content
        MockReleaseHandler.expected_token = "secret-token-xyz"

        public_url = f"http://127.0.0.1:{self.port}/releases/download/ai-seed-v1/cinebox_seed_full.sql.gz"
        api_base = f"http://127.0.0.1:{self.port}"

        exit_code = download_seed(
            repo="bneayoub/ft_transcendence",
            tag="ai-seed-v1",
            asset_name="cinebox_seed_full.sql.gz",
            dest_path=self.dest_path,
            expected_sha256=content_hash,
            url_override=public_url,
            token="secret-token-xyz",
            skip_cache=True,
            api_base=api_base,
        )

        self.assertEqual(exit_code, 0)
        self.assertTrue(os.path.exists(self.dest_path))
        with open(self.dest_path, "rb") as f:
            self.assertEqual(f.read(), content)

        # Check requests:
        # Request 1: public attempt -> 404
        # Request 2: API release query -> has Authorization: Bearer secret-token-xyz
        # Request 3: Asset download -> has Authorization: Bearer secret-token-xyz -> returns 302
        # Request 4: Storage request -> Authorization header MUST BE STRIPPED!
        storage_reqs = [r for r in MockReleaseHandler.requests_log if "/storage/seed.sql.gz" in r["path"]]
        self.assertEqual(len(storage_reqs), 1)
        storage_headers = storage_reqs[0]["headers"]
        self.assertNotIn("Authorization", storage_headers)
        self.assertNotIn("authorization", storage_headers)

    def test_404_without_auth_prints_clear_instructions(self):
        """4. Verify 404 without auth: outputs clear instructions and exits with code 1."""
        MockReleaseHandler.public_status = 404

        public_url = f"http://127.0.0.1:{self.port}/releases/download/ai-seed-v1/cinebox_seed_full.sql.gz"

        # Ensure no token in env and gh CLI is mocked as absent
        with patch.dict(os.environ, {}, clear=True), patch("shutil.which", return_value=None):
            stderr_capture = io.StringIO()
            with patch("sys.stderr", stderr_capture):
                exit_code = download_seed(
                    dest_path=self.dest_path,
                    expected_sha256="fakehash",
                    url_override=public_url,
                    token=None,
                    skip_cache=True,
                )

        self.assertEqual(exit_code, 1)
        output = stderr_capture.getvalue()
        self.assertIn("Error: Unable to download release asset from private repository", output)
        self.assertIn("gh auth login", output)
        self.assertIn("export GITHUB_TOKEN=", output)
        self.assertIn("Once the repository is made public", output)

    def test_checksum_mismatch_aborts_and_cleans_up(self):
        """5. Verify checksum mismatch: corrupted file aborts and is not retained."""
        MockReleaseHandler.public_status = 200
        MockReleaseHandler.public_content = b"corrupted payload"

        public_url = f"http://127.0.0.1:{self.port}/releases/download/ai-seed-v1/cinebox_seed_full.sql.gz"
        expected_hash = "0000000000000000000000000000000000000000000000000000000000000000"

        with patch.dict(os.environ, {}, clear=True), patch("shutil.which", return_value=None):
            stderr_capture = io.StringIO()
            with patch("sys.stderr", stderr_capture):
                exit_code = download_seed(
                    dest_path=self.dest_path,
                    expected_sha256=expected_hash,
                    url_override=public_url,
                    skip_cache=True,
                )

        self.assertEqual(exit_code, 1)
        self.assertFalse(os.path.exists(self.dest_path))
        self.assertFalse(os.path.exists(self.dest_path + ".tmp"))

    def test_redirect_handler_strips_authorization_headers(self):
        """6. Verify AuthStrippingRedirectHandler explicitly strips Authorization on redirect."""
        handler = AuthStrippingRedirectHandler()
        orig_req = urllib.request.Request(
            "https://api.github.com/repos/owner/repo/releases/assets/123",
            headers={"Authorization": "Bearer secret-token", "Accept": "application/octet-stream"},
        )
        new_url = "https://release-assets.githubusercontent.com/123?X-Amz-Signature=abc"
        new_req = handler.redirect_request(orig_req, None, 302, "Found", {}, new_url)

        self.assertIsNotNone(new_req)
        self.assertNotIn("Authorization", new_req.headers)
        self.assertNotIn("authorization", new_req.headers)
        self.assertNotIn("Authorization", new_req.unredirected_hdrs)
        self.assertNotIn("authorization", new_req.unredirected_hdrs)


if __name__ == "__main__":
    unittest.main()
