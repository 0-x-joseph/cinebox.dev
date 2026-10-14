import unittest

from fastapi.testclient import TestClient

from app.main import app


class PrometheusMetricsTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_metrics_endpoint_exposed(self):
        response = self.client.get("/metrics")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/plain", response.headers["content-type"])
        self.assertIn("ai_http_requests_total", response.text)
        self.assertIn("ai_http_request_duration_seconds", response.text)

    def test_requests_increment_counter_and_histogram(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)

        metrics_response = self.client.get("/metrics")
        self.assertEqual(metrics_response.status_code, 200)
        text = metrics_response.text

        self.assertIn('ai_http_requests_total{method="GET",route="/",status_code="200"}', text)
        self.assertIn('ai_http_request_duration_seconds_count{method="GET",route="/"}', text)

    def test_metrics_endpoint_does_not_count_itself(self):
        self.client.get("/metrics")
        self.client.get("/metrics")

        metrics_response = self.client.get("/metrics")
        text = metrics_response.text

        self.assertNotIn('route="/metrics"', text)

    def test_error_requests_record_status_code(self):
        response = self.client.get("/non-existent-probe-route-404")
        self.assertEqual(response.status_code, 404)

        metrics_response = self.client.get("/metrics")
        text = metrics_response.text

        self.assertIn('status_code="404"', text)


if __name__ == "__main__":
    unittest.main()
