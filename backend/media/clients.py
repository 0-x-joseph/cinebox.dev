import requests as re
from django.conf import settings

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
        print(default_params)

        if params:
            default_params.update(params)

        headers = {"accept": "application/json"}

        res = re.get(url, params=default_params, headers=headers)
        res.raise_for_status()

        return res.json()
