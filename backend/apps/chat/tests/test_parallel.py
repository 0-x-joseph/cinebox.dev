"""Regression coverage for dispatching async consumer tests to Django workers."""

import contextvars
import pickle
import unittest
from multiprocessing.reduction import ForkingPickler

from django.test import SimpleTestCase

from . import test_consumers


class ParallelConsumerSerializationTests(SimpleTestCase):
    def test_consumer_suites_round_trip_through_the_worker_pickler(self):
        loader = unittest.TestLoader()
        for case_class in (
            test_consumers.ChatConsumerTests,
            test_consumers.PresenceConsumerTests,
        ):
            with self.subTest(case=case_class.__name__):
                suite = loader.loadTestsFromTestCase(case_class)
                # Trusted, locally constructed test objects; no external pickle input.
                restored = pickle.loads(ForkingPickler.dumps(suite))  # nosec B301
                self.assertEqual(
                    [case.id() for case in restored],
                    [case.id() for case in suite],
                )
                for original, copied in zip(suite, restored):
                    self.assertEqual(copied.databases, {"default"})
                    self.assertIsNone(copied._asyncioRunner)
                    self.assertIsInstance(
                        copied._asyncioTestContext, contextvars.Context
                    )
                    self.assertIsNot(
                        copied._asyncioTestContext, original._asyncioTestContext
                    )

    def test_context_is_recreated_from_worker_state_and_isolated_per_test(self):
        marker = contextvars.ContextVar("parallel_test_marker")
        original = test_consumers.ChatConsumerTests("test_connect_no_auth_rejected")
        original._asyncioTestContext.run(marker.set, "parent-only")
        payload = ForkingPickler.dumps(original)

        token = marker.set("worker")
        try:
            # Payload was serialized from our own test object above.
            first = pickle.loads(payload)  # nosec B301
            second = pickle.loads(payload)  # nosec B301
        finally:
            marker.reset(token)

        self.assertEqual(first._asyncioTestContext.get(marker), "worker")
        first._asyncioTestContext.run(marker.set, "first-test")
        self.assertEqual(second._asyncioTestContext.get(marker), "worker")
        self.assertEqual(original._asyncioTestContext.get(marker), "parent-only")
