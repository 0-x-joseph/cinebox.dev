import requests as re
from django.conf import settings

from apps.media.exceptions import TMDBAPIError, TMDBConnectionError

BASE_URL = settings.TMDB_BASE_URL
API_KEY = settings.TMDB_API_KEY


class TMDBClient:
    def __init__(self, language="en-US", include_adult=False, page=0) -> None:
        self.language = language
        self.include_adult = include_adult
        self.page = page

    def _get(self, endpoint, params=None):
        url = f"{BASE_URL}/{endpoint}"
        default_params = {
            "api_key": API_KEY,
            "language": self.language,
        }
        if self.page > 0:
            default_params["page"] = self.page

        if params:
            default_params.update(params)

        headers = {"accept": "application/json"}

        try:
            res = re.get(url, params=default_params, headers=headers, timeout=10)
            res.raise_for_status()
            return res.json()
        except re.Timeout:
            raise TMDBConnectionError("Request to TMDB timed out")
        except re.ConnectionError:
            raise TMDBConnectionError("Unable to connect to TMDB API")
        except re.HTTPError as e:
            try:
                error_data = res.json()
                message = error_data.get("status_message", str(e))
            except Exception:
                message = str(e)
            if res.status_code == 404:
                raise TMDBAPIError(message, status_code=404)
            raise TMDBAPIError(message, status_code=res.status_code)
        except Exception:
            raise TMDBConnectionError("Unexpected error communicating with TMDB API")
