package ai.sentinelmarkets.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ServerDtosTest {
    @Test
    fun priceParserValidatesFreshnessAndMarksExpiry() {
        val snapshot = PriceSnapshot.fromJson(
            """
            {
              "symbol": "BTC",
              "price": 123456.78,
              "change_percent_24h": null,
              "source": "coingecko",
              "observed_at": "2026-09-25T00:00:00.123456+00:00",
              "stale_after": "2026-09-25T00:01:00.123456+00:00"
            }
            """.trimIndent(),
        )

        assertNotNull(snapshot)
        requireNotNull(snapshot)
        assertFalse(snapshot.isStale(snapshot.staleAfterEpochMillis - 1))
        assertTrue(snapshot.isStale(snapshot.staleAfterEpochMillis))
        assertEquals(null, snapshot.changePercent24h)
    }

    @Test
    fun priceParserRejectsInvalidFreshnessOrder() {
        val snapshot = PriceSnapshot.fromJson(
            """
            {
              "symbol": "BTC",
              "price": 1.0,
              "change_percent_24h": 0.0,
              "source": "coingecko",
              "observed_at": "2026-09-25T00:01:00Z",
              "stale_after": "2026-09-25T00:00:00Z"
            }
            """.trimIndent(),
        )

        assertNull(snapshot)
    }

    @Test
    fun paperParserRetainsAllowedNullLatestRun() {
        val snapshot = PaperStatusSnapshot.fromJson(
            """
            {
              "mode": "paper",
              "real_orders_enabled": false,
              "latest_run": null,
              "strategies": [
                {
                  "version": "v3.6",
                  "equity": 1001.5,
                  "realized_pnl": 1.5,
                  "fees": 0.2,
                  "open_positions": 0,
                  "return_pct": 0.15,
                  "net_liquidation_equity": 1001.5
                }
              ]
            }
            """.trimIndent(),
        )

        assertNotNull(snapshot)
        requireNotNull(snapshot)
        assertNull(snapshot.latestRun)
        assertEquals("paper", snapshot.mode)
        assertFalse(snapshot.realOrdersEnabled)
        assertEquals(1, snapshot.strategies.size)
    }

    @Test
    fun paperParserRejectsMalformedLatestRun() {
        val snapshot = PaperStatusSnapshot.fromJson(
            """
            {
              "mode": "paper",
              "real_orders_enabled": false,
              "latest_run": {
                "started_at": "2026-09-25T00:01:00Z",
                "finished_at": "2026-09-25T00:00:00Z",
                "status": "ok",
                "universe_size": 3,
                "tradable_quotes": 3
              },
              "strategies": []
            }
            """.trimIndent(),
        )

        assertNull(snapshot)
    }
}
