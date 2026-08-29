package ai.sentinelmarkets.mobile

import org.json.JSONObject

data class AuthIdentity(
    val subject: String,
    val role: String?,
) {
    companion object {
        fun fromJson(body: String): AuthIdentity? {
            val root = runCatching { JSONObject(body) }.getOrNull() ?: return null
            val user = root.optJSONObject("user") ?: return null
            val subject = user.optString("sub").takeIf { it.isNotBlank() } ?: return null
            val role = user.optString("role").takeIf { it.isNotBlank() }
            return AuthIdentity(subject = subject, role = role)
        }
    }
}

data class PriceSnapshot(
    val symbol: String,
    val price: Double,
    val changePercent24h: Double?,
    val source: String,
    val observedAt: String,
    val staleAfter: String,
) {
    companion object {
        fun fromJson(body: String): PriceSnapshot? {
            val root = runCatching { JSONObject(body) }.getOrNull() ?: return null
            val symbol = root.optString("symbol").takeIf { it.isNotBlank() } ?: return null
            val source = root.optString("source").takeIf { it.isNotBlank() } ?: return null
            val observedAt = root.optString("observed_at").takeIf { it.isNotBlank() } ?: return null
            val staleAfter = root.optString("stale_after").takeIf { it.isNotBlank() } ?: return null
            if (!root.has("price") || root.isNull("price")) return null
            val change = if (root.has("change_percent_24h") && !root.isNull("change_percent_24h")) {
                root.optDouble("change_percent_24h").takeUnless { it.isNaN() }
            } else {
                null
            }
            return PriceSnapshot(
                symbol = symbol,
                price = root.optDouble("price"),
                changePercent24h = change,
                source = source,
                observedAt = observedAt,
                staleAfter = staleAfter,
            )
        }
    }
}

data class PaperStrategySnapshot(
    val version: String,
    val equity: Double,
    val realizedPnl: Double,
    val fees: Double,
    val openPositions: Int,
    val returnPct: Double,
    val netLiquidationEquity: Double?,
)

data class PaperStatusSnapshot(
    val mode: String,
    val realOrdersEnabled: Boolean,
    val strategies: List<PaperStrategySnapshot>,
) {
    companion object {
        fun fromJson(body: String): PaperStatusSnapshot? {
            val root = runCatching { JSONObject(body) }.getOrNull() ?: return null
            val mode = root.optString("mode").takeIf { it.isNotBlank() } ?: return null
            if (!root.has("real_orders_enabled")) return null
            val strategiesJson = root.optJSONArray("strategies") ?: return null
            val strategies = buildList {
                for (index in 0 until strategiesJson.length()) {
                    val item = strategiesJson.optJSONObject(index) ?: continue
                    val version = item.optString("version").takeIf { it.isNotBlank() } ?: continue
                    add(
                        PaperStrategySnapshot(
                            version = version,
                            equity = item.optDouble("equity"),
                            realizedPnl = item.optDouble("realized_pnl"),
                            fees = item.optDouble("fees"),
                            openPositions = item.optInt("open_positions"),
                            returnPct = item.optDouble("return_pct"),
                            netLiquidationEquity = if (
                                item.has("net_liquidation_equity") &&
                                !item.isNull("net_liquidation_equity")
                            ) {
                                item.optDouble("net_liquidation_equity").takeUnless { it.isNaN() }
                            } else {
                                null
                            },
                        ),
                    )
                }
            }
            return PaperStatusSnapshot(
                mode = mode,
                realOrdersEnabled = root.optBoolean("real_orders_enabled", true),
                strategies = strategies,
            )
        }
    }
}
