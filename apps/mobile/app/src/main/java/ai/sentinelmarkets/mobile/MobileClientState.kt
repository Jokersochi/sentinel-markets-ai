package ai.sentinelmarkets.mobile

data class MobileClientState(
    val connection: ConnectionState = ConnectionState.CONNECTING,
    val availability: DataAvailability = DataAvailability.UNAVAILABLE,
    val identity: AuthIdentity? = null,
    val price: PriceSnapshot? = null,
    val paperStatus: PaperStatusSnapshot? = null,
    val correlationId: String? = null,
)

class MobileDashboardLoader(private val client: SentinelApiClient) {
    fun load(): MobileClientState {
        val identityResult = client.validateSession()
        if (identityResult !is ApiResult.Success) {
            return MobileClientState(connection = identityResult.toConnectionState())
        }

        val priceResult = client.getPrice("BTC")
        val paperResult = client.getPaperStatus()
        val price = (priceResult as? ApiResult.Success)?.value
        val paper = (paperResult as? ApiResult.Success)?.value

        if (paper?.realOrdersEnabled == true) {
            return MobileClientState(
                connection = ConnectionState.ERROR,
                identity = identityResult.value,
                correlationId = identityResult.correlationId,
            )
        }

        val dataFailure = firstFailure(priceResult, paperResult)
        val connection = dataFailure?.toConnectionState() ?: ConnectionState.CONNECTED
        return MobileClientState(
            connection = connection,
            availability = if (price != null || paper != null) {
                DataAvailability.CURRENT
            } else {
                DataAvailability.UNAVAILABLE
            },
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
