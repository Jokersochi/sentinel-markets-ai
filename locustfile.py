"""Locust load test script for Sentinel Markets AI API."""

from locust import HttpUser, between, task


class SentinelMarketsUser(HttpUser):
    """Simulated user that hits key API endpoints."""

    wait_time = between(1, 3)

    @task(3)
    def health_check(self) -> None:
        self.client.get("/health")

    @task(2)
    def brief(self) -> None:
        self.client.get("/api/v1/brief")

    @task(2)
    def analyze_btc(self) -> None:
        self.client.get("/api/v1/analyze/BTC")

    @task(1)
    def analyze_eth(self) -> None:
        self.client.get("/api/v1/analyze/ETH")

    @task(1)
    def price_btc(self) -> None:
        self.client.get("/api/v1/price/BTC")

    @task(1)
    def metrics(self) -> None:
        self.client.get("/metrics")
