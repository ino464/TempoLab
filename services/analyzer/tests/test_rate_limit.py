import unittest

from app.rate_limit import RateLimiter


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class RateLimiterTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.limiter = RateLimiter(
            per_client=2,
            client_window=60,
            total=3,
            total_window=600,
            clock=self.clock,
        )

    def test_allows_up_to_the_per_client_limit(self):
        self.assertIsNone(self.limiter.check("a"))
        self.assertIsNone(self.limiter.check("a"))
        self.assertIn("Try again later", self.limiter.check("a"))

    def test_clients_are_counted_separately(self):
        self.limiter.check("a")
        self.limiter.check("a")
        self.assertIsNone(self.limiter.check("b"))

    def test_window_slides(self):
        self.limiter.check("a")
        self.limiter.check("a")
        self.clock.now = 61
        self.assertIsNone(self.limiter.check("a"))

    def test_site_wide_cap_applies_to_everyone(self):
        for client in ("a", "b", "c"):
            self.assertIsNone(self.limiter.check(client))
        self.assertIn("limit for today", self.limiter.check("d"))
        self.clock.now = 601
        self.assertIsNone(self.limiter.check("d"))

    def test_refused_requests_are_not_counted(self):
        self.limiter.check("a")
        self.limiter.check("a")
        self.clock.now = 50
        for _ in range(3):
            self.assertIsNotNone(self.limiter.check("a"))
        # The first two have expired; the refusals at t=50 don't count.
        self.clock.now = 61
        self.assertIsNone(self.limiter.check("a"))
