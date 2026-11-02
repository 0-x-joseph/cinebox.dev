import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch

import httpx
import jwt
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import (
    SimpleTestCase,
    TestCase,
    TransactionTestCase,
    skipUnlessDBFeature,
)
from django.utils import timezone

from apps.activity.choices import EventType
from apps.activity.models import Activity
from apps.ai_gateway.client import AIClient
from apps.ai_gateway.models import Interaction
from apps.ai_gateway.services.interactions import (
    BATCH_SIZE,
    CLAIM_TTL_SECONDS,
    MAX_ATTEMPTS,
)
from apps.ai_gateway.tasks import deliver_user_batch, drain_outbox

User = get_user_model()


class InteractionClientContractTests(SimpleTestCase):
    def setUp(self):
        self.requests = []

        def receive(request):
            self.requests.append(request)
            return httpx.Response(200, json={"status": "success"})

        client = httpx.Client
        self.enterContext(
            patch(
                "apps.ai_gateway.client.httpx.Client",
                side_effect=lambda **kwargs: client(
                    transport=httpx.MockTransport(receive), **kwargs
                ),
            )
        )
        self.user_id = str(uuid.uuid4())

    def assert_identity(self, request):
        self.assertNotIn("authorization", request.headers)
        self.assertEqual(request.headers["content-type"], "application/json")
        claims = jwt.decode(
            request.headers["x-internal-auth"],
            settings.AI_SERVICE_SECRET,
            algorithms=["HS256"],
        )
        self.assertEqual(set(claims), {"user_id", "iat", "exp"})
        self.assertEqual(claims["user_id"], self.user_id)
        self.assertEqual(claims["exp"] - claims["iat"], 60)

    def test_bulk_wire_contract_is_unchanged(self):
        interactions = [
            {
                "tmdb_id": 550,
                "content_type": "movie",
                "action": "rate",
                "rating_value": 8.0,
                "created_at": "2026-10-30 10:20:30",
            }
        ]
        AIClient(base_url="https://ai.invalid/").bulk_forward_interactions(
            self.user_id, interactions
        )
        request = self.requests[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(
            str(request.url), "https://ai.invalid/ai/data/import?format=json"
        )
        self.assertEqual(
            json.loads(request.content),
            {
                "user_id": self.user_id,
                "interactions": interactions,
                "conversations": [],
            },
        )
        self.assert_identity(request)

    def test_single_interaction_wire_contract_is_unchanged(self):
        AIClient(base_url="https://ai.invalid").forward_interaction(
            self.user_id, action="view", tmdb_id="1396", content_type="tv"
        )
        request = self.requests[0]
        self.assertEqual(str(request.url), "https://ai.invalid/ai/interactions")
        self.assertEqual(
            json.loads(request.content),
            {
                "tmdb_id": 1396,
                "content_type": "tv",
                "action": "view",
                "rating_value": None,
            },
        )
        self.assert_identity(request)

    def test_all_existing_outbox_actions_are_preserved(self):
        self.assertEqual(
            set(Interaction.Action.values),
            {
                "view",
                "like",
                "dislike",
                "watchlist",
                "rate",
                "search_query",
                "removed_watchlist",
            },
        )


class DeliveryFixtures:
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(username="delivery-owner")
        self.other = User.objects.create_user(username="delivery-other")
        self.forward = self.enterContext(
            patch.object(
                AIClient,
                "bulk_forward_interactions",
                return_value={"status": "success"},
            )
        )
        self.delay = self.enterContext(
            patch("apps.ai_gateway.tasks.deliver_user_batch.delay")
        )

    def interaction(self, user=None, **changes):
        values = {
            "user_id": str((user or self.user).pk),
            "tmdb_id": 550,
            "content_type": "movie",
            "action": "view",
        }
        values.update(changes)
        return Interaction.objects.create(**values)


class DeliveryServiceTests(DeliveryFixtures, TestCase):
    def test_batch_sends_only_the_named_users_rows(self):
        own = self.interaction(action="rate", rating_value=8.0)
        other = self.interaction(self.other, tmdb_id=1396, content_type="tv")
        result = deliver_user_batch(str(self.user.pk), [own.pk, other.pk])
        self.assertEqual(result, {"status": "delivered", "count": 1})
        self.forward.assert_called_once_with(
            str(self.user.pk),
            [
                {
                    "tmdb_id": 550,
                    "content_type": "movie",
                    "action": "rate",
                    "rating_value": 8.0,
                    "created_at": own.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                }
            ],
        )
        other.refresh_from_db()
        self.assertFalse(other.delivered)
        self.assertEqual(other.attempts, 0)
        self.assertIsNone(other.claim_token)

    def test_failure_never_updates_another_users_attempts(self):
        own = self.interaction()
        other = self.interaction(self.other)
        self.forward.side_effect = OSError("upstream")
        with self.assertRaises(OSError):
            deliver_user_batch(str(self.user.pk), [own.pk, other.pk])
        own.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(own.attempts, 1)
        self.assertEqual(other.attempts, 0)
        self.assertFalse(other.delivered)

    def test_successful_delivery_clears_the_claim_and_is_idempotent(self):
        row = self.interaction()
        self.assertEqual(deliver_user_batch(str(self.user.pk), [row.pk])["count"], 1)
        self.assertEqual(
            deliver_user_batch(str(self.user.pk), [row.pk]),
            {"status": "already-delivered", "count": 0},
        )
        row.refresh_from_db()
        self.assertTrue(row.delivered)
        self.assertIsNone(row.claim_token)
        self.assertIsNone(row.claimed_until)
        self.assertFalse(row.processing)
        self.forward.assert_called_once()

    def test_dispatch_claim_blocks_legacy_jobs_until_the_lease_expires(self):
        row = self.interaction()
        with self.captureOnCommitCallbacks(execute=True):
            drain_outbox()
        self.assertEqual(deliver_user_batch(str(self.user.pk), [row.pk])["count"], 0)
        self.forward.assert_not_called()
        args = self.delay.call_args.args
        self.assertEqual(deliver_user_batch(*args)["count"], 1)

    def test_duplicate_job_cannot_deliver_a_processing_claim(self):
        self.interaction()
        with self.captureOnCommitCallbacks(execute=True):
            drain_outbox()
        args = self.delay.call_args.args

        def send(user_id, payload):
            self.assertEqual(deliver_user_batch(*args)["count"], 0)
            return {"status": "success"}

        self.forward.side_effect = send
        self.assertEqual(deliver_user_batch(*args)["count"], 1)
        self.forward.assert_called_once()

    def test_expired_claim_is_reassigned_and_old_jobs_are_fenced(self):
        self.interaction()
        with self.captureOnCommitCallbacks(execute=True):
            drain_outbox()
        old_args = self.delay.call_args.args
        later = timezone.now() + timedelta(seconds=CLAIM_TTL_SECONDS + 1)
        with (
            patch(
                "apps.ai_gateway.services.interactions.timezone.now", return_value=later
            ),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                drain_outbox()
            new_args = self.delay.call_args.args
            self.assertNotEqual(old_args[2], new_args[2])
            self.assertEqual(deliver_user_batch(*old_args)["count"], 0)
            self.assertEqual(deliver_user_batch(*new_args)["count"], 1)
        self.forward.assert_called_once()

    def test_late_success_does_not_overwrite_a_reclaimed_row(self):
        row = self.interaction()
        new_token = uuid.uuid4()

        def send(*args):
            Interaction.objects.filter(pk=row.pk).update(
                claim_token=new_token,
                claimed_until=timezone.now() + timedelta(seconds=120),
                processing=True,
            )

        self.forward.side_effect = send
        self.assertEqual(deliver_user_batch(str(self.user.pk), [row.pk])["count"], 0)
        row.refresh_from_db()
        self.assertFalse(row.delivered)
        self.assertEqual(row.claim_token, new_token)

    def test_late_failure_does_not_clear_a_newer_claim(self):
        row = self.interaction()
        new_token = uuid.uuid4()

        def send(*args):
            Interaction.objects.filter(pk=row.pk).update(claim_token=new_token)
            raise OSError("upstream")

        self.forward.side_effect = send
        with self.assertRaises(OSError):
            deliver_user_batch(str(self.user.pk), [row.pk])
        row.refresh_from_db()
        self.assertEqual(row.attempts, 0)
        self.assertEqual(row.claim_token, new_token)

    def test_persisted_backoff_is_the_only_retry_schedule(self):
        row = self.interaction()
        now = timezone.now()
        self.forward.side_effect = OSError("upstream")
        for attempt in range(MAX_ATTEMPTS):
            with patch(
                "apps.ai_gateway.services.interactions.timezone.now", return_value=now
            ):
                with self.assertRaises(OSError):
                    deliver_user_batch(str(self.user.pk), [row.pk])
                row.refresh_from_db()
                self.assertEqual(row.attempts, attempt + 1)
                self.assertEqual(
                    row.available_at, now + timedelta(seconds=30 * 2**attempt)
                )
                self.assertIsNone(row.claim_token)
                self.assertFalse(row.processing)
                with self.captureOnCommitCallbacks(execute=True):
                    self.assertEqual(drain_outbox(), {"dispatched": 0})
                self.assertEqual(
                    deliver_user_batch(str(self.user.pk), [row.pk])["count"], 0
                )
            now = row.available_at
        with patch(
            "apps.ai_gateway.services.interactions.timezone.now", return_value=now
        ):
            self.assertEqual(drain_outbox(), {"dispatched": 0})
            self.assertEqual(
                deliver_user_batch(str(self.user.pk), [row.pk])["count"], 0
            )
        self.assertEqual(self.forward.call_count, 5)
        self.delay.assert_not_called()

    def test_drain_preserves_per_user_grouping_and_batch_limit(self):
        rows = [
            self.interaction(self.user if number % 2 else self.other)
            for number in range(5)
        ]
        with (
            patch("apps.ai_gateway.services.interactions.BATCH_SIZE", 3),
            self.captureOnCommitCallbacks(execute=True),
        ):
            result = drain_outbox()
        self.assertEqual(result, {"dispatched": 3, "users": 2})
        ids = []
        for call in self.delay.call_args_list:
            user_id, row_ids, token = call.args
            self.assertEqual(
                Interaction.objects.filter(pk__in=row_ids, user_id=user_id).count(),
                len(row_ids),
            )
            self.assertIsInstance(uuid.UUID(token), uuid.UUID)
            ids.extend(row_ids)
        self.assertEqual(sorted(ids), [row.pk for row in rows[:3]])
        self.assertEqual(BATCH_SIZE, 500)

    def test_broker_failure_releases_only_its_claim_and_other_users_still_dispatch(
        self,
    ):
        own = self.interaction()
        other = self.interaction(self.other)

        def queue(user_id, row_ids, token):
            if user_id == str(self.user.pk):
                raise ConnectionError("broker")

        self.delay.side_effect = queue
        with self.captureOnCommitCallbacks(execute=True):
            drain_outbox()
        own.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(self.delay.call_count, 2)
        self.assertIsNone(own.claim_token)
        self.assertIsNotNone(other.claim_token)
        self.assertFalse(own.delivered)
        self.assertEqual(own.attempts, 0)

    def test_malformed_activities_do_not_break_the_owning_action(self):
        for properties in (
            ["not", "an", "object"],
            {"tmdb_id": "invalid", "media_type": "movie"},
            {"tmdb_id": True, "media_type": "movie"},
            {"tmdb_id": 550, "media_type": "movie", "rating": "invalid"},
        ):
            with self.subTest(properties=properties):
                Activity.objects.create(
                    user=self.user,
                    event_type=EventType.MEDIA_RATED,
                    properties=properties,
                )
        self.assertFalse(Interaction.objects.exists())

    def test_activity_rollback_also_removes_its_interaction(self):
        with self.assertRaises(RuntimeError), transaction.atomic():
            Activity.objects.create(
                user=self.user,
                event_type=EventType.MOVIE_VIEW,
                properties={"tmdb_id": 550, "media_type": "movie"},
            )
            self.assertEqual(Interaction.objects.count(), 1)
            raise RuntimeError("rollback")
        self.assertFalse(Interaction.objects.exists())


class DeliveryTransactionTests(DeliveryFixtures, TransactionTestCase):
    def test_dispatch_waits_for_commit_and_rollback_discards_claims_and_jobs(self):
        row = self.interaction()
        with self.assertRaises(RuntimeError), transaction.atomic():
            drain_outbox()
            self.delay.assert_not_called()
            raise RuntimeError("rollback")
        row.refresh_from_db()
        self.assertIsNone(row.claim_token)
        with transaction.atomic():
            drain_outbox()
            self.delay.assert_not_called()
        self.delay.assert_called_once()

    def test_http_delivery_happens_without_a_database_transaction(self):
        row = self.interaction()

        def send(*args):
            self.assertFalse(connection.in_atomic_block)

        self.forward.side_effect = send
        self.assertEqual(deliver_user_batch(str(self.user.pk), [row.pk])["count"], 1)

    def run_concurrently(self, operation):
        barrier = threading.Barrier(2)

        def worker():
            try:
                barrier.wait(timeout=10)
                return operation()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker) for _ in range(2)]
            return [future.result(timeout=20) for future in futures]

    @skipUnlessDBFeature("has_select_for_update")
    def test_simultaneous_drains_do_not_publish_duplicate_claims(self):
        rows = [self.interaction(), self.interaction(self.other)]
        results = self.run_concurrently(drain_outbox)
        self.assertEqual(sum(result["dispatched"] for result in results), 2)
        self.assertEqual(self.delay.call_count, 2)
        ids = [row_id for call in self.delay.call_args_list for row_id in call.args[1]]
        self.assertCountEqual(ids, [row.pk for row in rows])

    @skipUnlessDBFeature("has_select_for_update")
    def test_simultaneous_legacy_jobs_deliver_only_once(self):
        row = self.interaction()
        results = self.run_concurrently(
            lambda: deliver_user_batch(str(self.user.pk), [row.pk])
        )
        self.assertEqual(sum(result["count"] for result in results), 1)
        self.forward.assert_called_once()

    @skipUnlessDBFeature("has_select_for_update")
    def test_duplicate_claim_job_skips_while_first_worker_is_sending(self):
        self.interaction()
        drain_outbox()
        args = self.delay.call_args.args
        started, release = threading.Event(), threading.Event()

        def send(*args):
            started.set()
            if not release.wait(timeout=10):
                raise TimeoutError("delivery was not released")

        def worker():
            try:
                return deliver_user_batch(*args)
            finally:
                connections.close_all()

        self.forward.side_effect = send
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(worker)
            try:
                self.assertTrue(started.wait(timeout=10))
                self.assertEqual(pool.submit(worker).result(timeout=10)["count"], 0)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=10)["count"], 1)
        self.forward.assert_called_once()


class DeliveryMigrationTests(TransactionTestCase):
    def test_existing_interactions_keep_their_payload_and_delivery_state(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        old = ("ai_gateway", "0001_initial")
        executor.migrate([old])
        try:
            model = executor.loader.project_state([old]).apps.get_model(
                "ai_gateway", "Interaction"
            )
            row = model.objects.create(
                user_id="legacy-user",
                tmdb_id=550,
                content_type="movie",
                action="rate",
                rating_value=8.0,
                delivered=True,
                attempts=2,
            )
            timestamp = row.timestamp
            MigrationExecutor(connection).migrate(latest)
            current = Interaction.objects.get(pk=row.pk)
            self.assertEqual(current.timestamp, timestamp)
            self.assertEqual(current.user_id, "legacy-user")
            self.assertEqual(current.tmdb_id, 550)
            self.assertEqual(current.rating_value, 8.0)
            self.assertTrue(current.delivered)
            self.assertEqual(current.attempts, 2)
            self.assertIsNone(current.claim_token)
            self.assertIsNone(current.claimed_until)
            self.assertFalse(current.processing)
            self.assertIsNotNone(current.available_at)
        finally:
            MigrationExecutor(connection).migrate(latest)
