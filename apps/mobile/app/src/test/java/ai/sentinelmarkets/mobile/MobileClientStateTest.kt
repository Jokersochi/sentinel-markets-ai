package ai.sentinelmarkets.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class MobileClientStateTest {
    @Test
    fun expiredPriceIsMarkedStale() {
        val api = FakeSentinelApi(
            price = ApiResult.Success(price(staleAfter = 1_000L), "price-correlation"),
            paper = ApiResult.Success(validPaper(), "paper-correlation"),
        )
        val state = MobileDashboardLoader(api) { 2_000L }.load()

        assertEquals(ConnectionState.CONNECTED, state.connection)
        assertEquals(DataAvailability.STALE, state.availability)
    }

    @Test
    fun refreshFreshnessReclassifiesAPreviouslyCurrentPrice() {
        val initial = MobileClientState(
            connection = ConnectionState.CONNECTED,
            availability = DataAvailability.CURRENT,
            price = price(staleAfter = 2_000L),
        )

        assertEquals(DataAvailability.CURRENT, initial.refreshFreshness(1_999L).availability)
        assertEquals(DataAvailability.STALE, initial.refreshFreshness(2_000L).availability)
    }

    @Test
    fun paperPerformanceIsHiddenWhenLatestRunIsMissing() {
        val api = FakeSentinelApi(
            price = ApiResult.Success(price(staleAfter = 10_000L), null),
            paper = ApiResult.Success(
                validPaper().copy(latestRun = null),
                null,
            ),
        )
        val state = MobileDashboardLoader(api) { 1_000L }.load()

        assertEquals(ConnectionState.CONNECTED, state.connection)
        assertNull(state.paperStatus)
    }

    @Test
    fun nonPaperServerModeFailsClosedEvenWhenRealOrdersAreFalse() {
        val api = FakeSentinelApi(
            price = ApiResult.Success(price(staleAfter = 10_000L), null),
            paper = ApiResult.Success(
                validPaper().copy(mode = "live", realOrdersEnabled = false),
                null,
            ),
        )
        val state = MobileDashboardLoader(api) { 1_000L }.load()

        assertEquals(ConnectionState.ERROR, state.connection)
        assertNull(state.paperStatus)
    }

    private fun price(staleAfter: Long) = PriceSnapshot(
        symbol = "BTC",
        price = 100_000.0,
        changePercent24h = null,
        source = "coingecko",
        observedAt = "2026-09-25T00:00:00Z",
        staleAfter = "2026-09-25T00:01:00Z",
        observedAtEpochMillis = 0L,
        staleAfterEpochMillis = staleAfter,
    )

    private fun validPaper() = PaperStatusSnapshot(
        mode = "paper",
        realOrdersEnabled = false,
        latestRun = PaperRunSnapshot(
            startedAt = "2026-09-25T00:00:00Z",
            finishedAt = "2026-09-25T00:00:30Z",
            status = "ok",
            universeSize = 3,
            tradableQuotes = 3,
        ),
        strategies = listOf(
            PaperStrategySnapshot(
                version = "v3.6",
                equity = 1000.0,
                realizedPnl = 0.0,
                fees = 0.0,
                openPositions = 0,
                returnPct = 0.0,
                netLiquidationEquity = 1000.0,
            ),
        ),
    )

    private class FakeSentinelApi(
        private val identity: ApiResult<AuthIdentity> = ApiResult.Success(
            AuthIdentity(subject = "mobile-test", role = "user"),
            "auth-correlation",
        ),
        private val price: ApiResult<PriceSnapshot>,
        private val paper: ApiResult<PaperStatusSnapshot>,
    ) : SentinelApi {
        override fun validateSession(): ApiResult<AuthIdentity> = identity
        override fun getPrice(symbol: String): ApiResult<PriceSnapshot> = price
        override fun getPaperStatus(): ApiResult<PaperStatusSnapshot> = paper
    }
}
