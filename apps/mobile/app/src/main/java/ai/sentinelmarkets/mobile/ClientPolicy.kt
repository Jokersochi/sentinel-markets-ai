package ai.sentinelmarkets.mobile

object ClientPolicy {
    const val executionMode = "paper"
    const val realOrdersEnabled = false
}

enum class ConnectionState {
    NOT_CONNECTED,
}

enum class DataAvailability {
    UNAVAILABLE,
}
