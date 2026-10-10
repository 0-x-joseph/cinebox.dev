import json
from http import HTTPStatus
from unittest.mock import Mock
from uuid import UUID

from django.conf import settings
from django.test import RequestFactory, TestCase
from rest_framework import status
from rest_framework.response import Response

from core.renderers import StandardJSONRenderer
from core.responses import error_response, success_response


class StandardJSONRendererTests(TestCase):
    def setUp(self):
        self.renderer = StandardJSONRenderer()
        self.factory = RequestFactory()

    def _render(self, data, response=None, request_meta=None, request=None):
        if request is None:
            request = self.factory.get("/api/v1/test/", **(request_meta or {}))
        context = {"request": request}
        if response is not None:
            context["response"] = response
        rendered = self.renderer.render(
            data,
            accepted_media_type="application/json",
            renderer_context=context,
        )
        return json.loads(rendered)

    def test_success_envelope(self):
        response = Response({"hello": "world"}, status=status.HTTP_200_OK)
        envelope = self._render({"hello": "world"}, response)
        self.assertTrue(envelope["success"])
        self.assertEqual(envelope["status_code"], 200)
        self.assertEqual(envelope["message"], "OK")
        self.assertEqual(envelope["data"], {"hello": "world"})
        self.assertIsNone(envelope["errors"])

    def test_success_meta_fields(self):
        envelope = self._render({"hello": "world"}, Response({}, status=200))
        self.assertEqual(envelope["meta"]["api_version"], settings.API_VERSION)
        self.assertIn("request_id", envelope["meta"])
        self.assertIn("timestamp", envelope["meta"])

    def test_success_status_message(self):
        envelope = self._render({"x": 1}, Response({}, status=201))
        self.assertEqual(envelope["message"], HTTPStatus(201).phrase)

    def test_error_envelope(self):
        response = Response({"detail": "Not found"}, status=status.HTTP_404_NOT_FOUND)
        envelope = self._render({"detail": "Not found"}, response)
        self.assertFalse(envelope["success"])
        self.assertEqual(envelope["status_code"], 404)
        self.assertEqual(envelope["message"], "Not Found")
        self.assertIsNone(envelope["data"])
        self.assertEqual(envelope["errors"], {"detail": "Not found"})

    def test_no_response_defaults_to_200(self):
        envelope = self._render({"hello": "world"})
        self.assertTrue(envelope["success"])
        self.assertEqual(envelope["status_code"], 200)

    def test_pagination_moved_to_meta(self):
        data = {
            "count": 3,
            "next": "http://x/?limit=2&offset=2",
            "previous": None,
            "results": [1, 2, 3],
        }
        envelope = self._render(data, Response({}, status=200))
        self.assertEqual(envelope["data"], [1, 2, 3])
        self.assertEqual(envelope["meta"]["pagination"]["count"], 3)
        self.assertIn("next", envelope["meta"]["pagination"])
        self.assertIn("previous", envelope["meta"]["pagination"])

    def test_partial_pagination_not_treated_as_paginated(self):
        data = {"count": 3, "results_missing_previous": True}
        envelope = self._render(data, Response({}, status=200))
        self.assertEqual(envelope["data"], data)

    def test_custom_meta_merged_and_removed_from_payload(self):
        envelope = self._render(
            {"key": "value", "meta": {"plan": "pro"}}, Response({}, status=200)
        )
        self.assertEqual(envelope["data"], {"key": "value"})
        self.assertEqual(envelope["meta"]["plan"], "pro")

    def test_request_id_from_header(self):
        envelope = self._render(
            {"x": 1},
            Response({}, status=200),
            request_meta={"HTTP_X_Request_Id": "req-123"},
        )
        self.assertEqual(envelope["meta"]["request_id"], "req-123")

    def test_request_id_generated_when_header_absent(self):
        envelope = self._render({"x": 1}, Response({}, status=200))
        request_id = envelope["meta"]["request_id"]
        self.assertIsInstance(request_id, str)
        self.assertEqual(str(UUID(request_id)), request_id)

    def test_request_id_from_normalized_header(self):
        envelope = self._render(
            {"x": 1},
            Response({}, status=200),
            request_meta={"HTTP_X_REQUEST_ID": "req-normalized"},
        )
        self.assertEqual(envelope["meta"]["request_id"], "req-normalized")

    def test_middleware_request_id_takes_precedence_over_header(self):
        request = self.factory.get("/api/v1/test/", HTTP_X_REQUEST_ID="from-header")
        request.request_id = "from-middleware"
        envelope = self._render({"x": 1}, Response({}, status=200), request=request)
        self.assertEqual(envelope["meta"]["request_id"], "from-middleware")

    def test_mock_request_id_never_reaches_the_json_encoder(self):
        for request_meta in ({}, {"HTTP_X_REQUEST_ID": "from-header"}):
            with self.subTest(request_meta=request_meta):
                request = Mock()
                request.META = request_meta
                # Fail immediately if this regresses, rather than letting
                # DRF repeatedly serialize new mocks and exhaust memory.
                request.request_id.tolist.side_effect = AssertionError(
                    "Non-string request_id reached the JSON encoder"
                )
                envelope = self._render(
                    {"x": 1},
                    Response({}, status=200),
                    request=request,
                )
                request_id = envelope["meta"]["request_id"]
                self.assertIsInstance(request_id, str)
                if request_meta:
                    self.assertEqual(request_id, "from-header")
                else:
                    self.assertEqual(str(UUID(request_id)), request_id)

    def test_success_with_none_data(self):
        envelope = self._render(None, Response({}, status=200))
        self.assertTrue(envelope["success"])
        self.assertIsNone(envelope["data"])
        self.assertIsNone(envelope["errors"])

    def test_status_code_boundary(self):
        envelope = self._render(
            {"x": 1}, Response({}, status=status.HTTP_204_NO_CONTENT)
        )
        self.assertTrue(envelope["success"])
        self.assertEqual(envelope["message"], "No Content")


class SuccessResponseTests(TestCase):
    def test_default_status_and_data(self):
        response = success_response({"a": 1})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, {"a": 1})
        self.assertNotIn("X-Message", response)

    def test_custom_status(self):
        response = success_response({"a": 1}, status_code=status.HTTP_201_CREATED)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_empty_data_yields_empty_dict(self):
        response = success_response()
        self.assertEqual(response.data, {})

    def test_message_sets_header(self):
        response = success_response({"a": 1}, message="done")
        self.assertEqual(response["X-Message"], "done")

    def test_meta_merged_into_dict_data(self):
        response = success_response({"a": 1}, meta={"plan": "pro"})
        self.assertEqual(response.data, {"a": 1, "meta": {"plan": "pro"}})

    def test_meta_not_merged_for_non_dict_data(self):
        response = success_response([1, 2], meta={"plan": "pro"})
        self.assertEqual(response.data, [1, 2])


class ErrorResponseTests(TestCase):
    def test_default_status_and_errors(self):
        response = error_response({"field": ["bad"]})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data, {"field": ["bad"]})

    def test_empty_errors_yields_empty_dict(self):
        response = error_response()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data, {})

    def test_custom_status(self):
        response = error_response(
            {"detail": "x"}, status_code=status.HTTP_404_NOT_FOUND
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_message_sets_header(self):
        response = error_response({"detail": "x"}, message="oops")
        self.assertEqual(response["X-Message"], "oops")


class RendererResponsesIntegrationTests(TestCase):
    def test_success_response_renders_into_envelope(self):
        renderer = StandardJSONRenderer()
        response = success_response({"hello": "world"}, message="hi")
        request = RequestFactory().get("/api/v1/test/")
        rendered = json.loads(
            renderer.render(
                response.data,
                accepted_media_type="application/json",
                renderer_context={"request": request, "response": response},
            )
        )
        self.assertTrue(rendered["success"])
        self.assertEqual(rendered["data"], {"hello": "world"})
        self.assertIn("meta", rendered)

    def test_error_response_renders_into_envelope(self):
        renderer = StandardJSONRenderer()
        response = error_response({"detail": "Not found"}, status_code=404)
        request = RequestFactory().get("/api/v1/test/")
        rendered = json.loads(
            renderer.render(
                response.data,
                accepted_media_type="application/json",
                renderer_context={"request": request, "response": response},
            )
        )
        self.assertFalse(rendered["success"])
        self.assertEqual(rendered["errors"], {"detail": "Not found"})
