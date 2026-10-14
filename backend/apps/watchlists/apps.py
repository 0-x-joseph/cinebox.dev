from django.apps import AppConfig


class WatchlistConfig(AppConfig):
    name = "apps.watchlists"
    verbose_name = "Watchlist App"

    def ready(self):
        import apps.watchlists.signals  # noqa: F401 -- Create default watchlists.
