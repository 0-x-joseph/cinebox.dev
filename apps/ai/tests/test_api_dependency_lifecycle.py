import unittest
from unittest.mock import MagicMock, patch

from app.api.routes import analytics, chat, data_transfer, interactions, recommendations
from app.core.config import Settings


class ApiDependencyLifecycleTests(unittest.TestCase):
    def assert_dependency_closes_connection(self, module, factory, *args):
        connection = MagicMock()
        with patch.object(module, "get_postgres_connection", return_value=connection):
            dependency = factory(*args)
            next(dependency)
            connection.close.assert_not_called()
            dependency.close()
            connection.close.assert_called_once_with()

    def test_request_scoped_database_dependencies_close_connections(self):
        cases = [
            (recommendations, recommendations.get_repository, ()),
            (recommendations, recommendations.get_recommender_service, ()),
            (interactions, interactions.get_interaction_repository, ()),
            (data_transfer, data_transfer.get_data_transfer_service, ()),
            (chat, chat.get_conversation_repository, ()),
            (analytics, analytics.get_analytics_service, (Settings(),)),
        ]

        for module, factory, args in cases:
            with self.subTest(factory=factory.__name__):
                self.assert_dependency_closes_connection(module, factory, *args)


if __name__ == "__main__":
    unittest.main()
