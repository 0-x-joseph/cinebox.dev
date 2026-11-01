class AIGatewayError(Exception):
    def __init__(self, detail="AI service proxy error", status_code=502, headers=None):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code
        self.headers = headers or {}
