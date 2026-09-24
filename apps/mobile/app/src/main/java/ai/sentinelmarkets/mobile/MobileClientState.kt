package ai.sentinelmarkets.mobile

data class MobileClientState(
    val connection: ConnectionState = ConnectionState.CONNECTING,
    val availability: DataAvailability = DataAvailability.UNAVAILABLE,
    val identity: AuthIdentity? = null,
    val price: PriceSnapshot? = null,
    val paperStatus: PaperStatusSnapshot? = null,
    val correlationId: String? = null,
) {
    fun refreshFreshness(nowEpochMillis: Long): MobileClientState {
        val snapshot = price ?: return this
        val nextAvailability = if (snapshot.isStale(nowEpochMillis)) {
            DataAvailability.STALE
        } else {
            DataAvailability.CURRENT
        }
        return if (availability == nextAvailability) this else copy(availability = nextAvailability)
    }
}

class MobileDashboardLoader(
    private val client: SentinelApi,
    private val nowEpochMillis: () -> Long = System::currentTimeMillis,
) {
    fun load(): MobileClientState {
        val identityResult = client.validateSession()
        if (identityResult !is ApiResult.Success) {
            return MobileClientState(connection = identityResult.toConnectionState())
        }

        val priceResult = client.getPrice("BTC")
        val paperResult = client.getPaperStatus()
        val price = (priceResult as? ApiResult.Success)?.value
        val rawPaper = (paperResult as? ApiResult.Success)?.value

        if (
            rawPaper != null &&
            (rawPaper.mode != ClientPolicy.executionMode ||
                rawPaper.realOrdersEnabled != ClientPolicy.realOrdersEnabled)
        ) {
            return MobileClientState(
                connection = ConnectionState.ERROR,
                identity = identityResult.value,
                price = price,
                correlationId = (
                    (priceResult as? ApiResult.Success)?.correlationId
                        ?: (paperResult as? ApiResult.Success)?.correlationId
                        ?: identityResult.correlationId
                    ),
            )
        }

        val paper = rawPaper?.takeIf { it.latestRun != null }
        val dataFailure = firstFailure(priceResult, paperResult)
        val connection = dataFailure?.toConnectionState() ?: ConnectionState.CONNECTED
        val availability = when {
            price?.isStale(nowEpochMillis()) == true -> DataAvailability.STALE
            price != null -> DataAvailability.CURRENT
            paper != null -> DataAvailability.CURRENT
            else -> DataAvailability.UNAVAILABLE
        }

        return MobileClientState(
            connection = connection,
            availability = availability,
            identity = identityResult.value,
            price = price,
            paperStatus = paper,
            correlationId = (
                (priceResult as? ApiResult.Success)?.correlationId
                    ?: (paperResult as? ApiResult.Success)?.correlationId
                    ?: identityResult.correlationId
                ),
        )
    }

    private fun firstFailure(vararg results: ApiResult<*>): ApiResult<*>? =
        results.firstOrNull { it !is ApiResult.Success }
}

private fun ApiResult<*>.toConnectionState(): ConnectionState = when (this) {
    ApiResult.NotConfigured -> ConnectionState.NOT_CONFIGURED
    ApiResult.AuthRequired -> ConnectionState.AUTH_REQUIRED
    ApiResult.Forbidden -> ConnectionState.FORBIDDEN
    ApiResult.RateLimited -> ConnectionState.RATE_LIMITED
    ApiResult.Unavailable -> ConnectionState.UNAVAILABLE
    ApiResult.NetworkError -> ConnectionState.UNAVAILABLE
    ApiResult.InvalidPayload -> ConnectionState.ERROR
    is ApiResult.HttpError -> ConnectionState.ERROR
    is ApiResult.Success -> ConnectionState.CONNECTED
}
