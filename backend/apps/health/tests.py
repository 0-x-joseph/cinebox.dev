from django.test import SimpleTestCase


class MetricsEndpointTests(SimpleTestCase):
    def test_metrics_are_exposed_in_prometheus_format(self):
        response = self.client.get("/metrics")

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/plain", response["Content-Type"])
        self.assertIn(b"django_http_requests", response.content)
