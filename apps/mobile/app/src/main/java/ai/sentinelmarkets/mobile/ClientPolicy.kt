package ai.sentinelmarkets.mobile

object ClientPolicy {
    const val executionMode = "paper"
    const val realOrdersEnabled = false
}

enum class ConnectionState {
    NOT_CONFIGURED,
    AUTH_REQUIRED,
    CONNECTING,
    CONNECTED,
    FORBIDDEN,
    RATE_LIMITED,
    UNAVAILABLE,
    ERROR,
}

enum class DataAvailability {
    UNAVAILABLE,
    FIXTURE,
    CURRENT,
    STALE,
}
