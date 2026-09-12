from django.utils.deprecation import MiddlewareMixin
import json
import logging
import time

logger = logging.getLogger("trans")


class RequestResponseLoggingMiddleware(MiddlewareMixin):
    def process_request(self, request):
        if request.path.startswith("/api/v1/health/"):
            return None
        if request.path.startswith("/api/"):
            log_data = {
                "method": request.method,
                "path": request.path,
                "user": (
                    str(request.user) if request.user.is_authenticated else "Anonymous"
                ),
                "ip": self.get_client_ip(request),
            }

            if request.GET:
                log_data["query_params"] = request.GET.dict()

            logger.info(f"API Request: {json.dumps(log_data)}")

    def process_response(self, request, response):
        if request.path.startswith("/api/v1/health/"):
            return response
        if request.path.startswith("/api/"):
            log_data = {
                "method": request.method,
                "path": request.path,
                "status_code": response.status_code,
            }

            if response.status_code >= 400:
                logger.warning(f"API Error Response: {json.dumps(log_data)}")
            else:
                logger.info(f"API Response: {json.dumps(log_data)}")

        return response

    def get_client_ip(self, request):
        x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
        if x_forwarded_for:
            ip = x_forwarded_for.split(",")[0]
        else:
            ip = request.META.get("REMOTE_ADDR")
        return ip


class PerformanceLoggingMiddleware(MiddlewareMixin):
    SLOW_REQUEST_THRESHOLD = 1.0

    def process_request(self, request):
        if request.path.startswith("/api/v1/health/"):
            return None
        request.start_time = time.time()

    def process_response(self, request, response):
        if request.path.startswith("/api/v1/health/"):
            return response
        if hasattr(request, "start_time"):
            duration = time.time() - request.start_time

            if duration > self.SLOW_REQUEST_THRESHOLD:
                log_data = {
                    "method": request.method,
                    "path": request.path,
                    "duration": duration,
                    "status_code": response.status_code,
                }
                logger.warning(f"Slow Request: {json.dumps(log_data)}")
        return response
