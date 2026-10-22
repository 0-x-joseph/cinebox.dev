"""Dump route metadata inside the real API container, without reading secrets."""

import json
import os
import re

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")

import django

django.setup()

from django.urls import URLPattern, URLResolver, get_resolver


def walk(patterns, prefix=""):
    for pattern in patterns:
        route = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            yield from walk(pattern.url_patterns, route)
        elif isinstance(pattern, URLPattern):
            callback = pattern.callback
            cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
            methods = []
            if cls:
                methods = [name.upper() for name in getattr(cls, "http_method_names", [])
                           if name not in ("options", "head") and hasattr(cls, name)]
            is_api = route.startswith("api/")
            if not methods:
                methods = ["GET"]
            path = "/" + route
            path = re.sub(r"\(\?P<(\w+)>[^)]+\)", r"{\1}", path)
            path = re.sub(r"<(?:(?:int|str|uuid|slug|path):)?([^>]+)>", r"{\1}", path)
            path = path.replace("^", "").replace("$", "").replace("\\Z", "")
            optional_slash = "/?" in path
            path = re.sub(r"/{2,}", "/", path.replace("/?", "/"))
            yield {
                "path": path, "route": route, "name": pattern.name,
                "aliases": [path.rstrip("/")] if optional_slash else [],
                "methods": sorted(methods), "api": is_api,
                "view": f"{callback.__module__}.{getattr(callback, '__name__', '')}",
                "permissions": [item.__name__ for item in getattr(cls, "permission_classes", [])]
                if cls else [],
                "cookie_entry": bool(cls and any(base.__name__ == "CookieIssuingCSRFMixin"
                                                 for base in cls.__mro__)),
                "session_auth": bool(cls and any(item.__name__ == "SessionAuthentication"
                                                 for item in getattr(cls, "authentication_classes", []))),
            }


records = list(walk(get_resolver().url_patterns))
# Earlier explicit overrides win resolution over library includes.
unique = {}
for record in records:
    if record["path"] in unique:
        first = unique[record["path"]]
        first["aliases"] = sorted(set(first["aliases"] + record["aliases"]))
    else:
        unique[record["path"]] = record
print("POSTMAN_ROUTES=" + json.dumps(list(unique.values())))
