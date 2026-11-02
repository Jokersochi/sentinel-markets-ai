package ai.sentinelmarkets.mobile

import java.text.SimpleDateFormat
import java.util.Locale
import org.json.JSONObject

data class AuthIdentity(
    val subject: String,
    val role: String?,
) {
    companion object {
        fun fromJson(body: String): AuthIdentity? {
            val root = runCatching { JSONObject(body) }.getOrNull() ?: return null
            val user = root.optJSONObject("user") ?: return null
            val subject = user.stringOrNull("sub") ?: return null
            val role = user.stringOrNull("role")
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
    val observedAtEpochMillis: Long,
    val staleAfterEpochMillis: Long,
) {
    fun isStale(nowEpochMillis: Long): Boolean = nowEpochMillis >= staleAfterEpochMillis

    companion object {
        fun fromJson(body: String): PriceSnapshot? {
            val root = runCatching { JSONObject(body) }.getOrNull() ?: return null
            val symbol = root.stringOrNull("symbol") ?: return null
            val source = root.stringOrNull("source") ?: return null
            val observedAt = root.stringOrNull("observed_at") ?: return null
            val staleAfter = root.stringOrNull("stale_after") ?: return null
            val observedAtMillis = parseIsoTimestampMillis(observedAt) ?: return null
            val staleAfterMillis = parseIsoTimestampMillis(staleAfter) ?: return null
            if (staleAfterMillis <= observedAtMillis) return null
            val price = root.finiteDoubleOrNull("price")?.takeIf { it > 0.0 } ?: return null
            val change = if (root.has("change_percent_24h") && !root.isNull("change_percent_24h")) {
                root.finiteDoubleOrNull("change_percent_24h") ?: return null
            } else {
                null
            }
            return PriceSnapshot(
                symbol = symbol,
                price = price,
                changePercent24h = change,
                source = source,
                observedAt = observedAt,
                staleAfter = staleAfter,
                observedAtEpochMillis = observedAtMillis,
                staleAfterEpochMillis = staleAfterMillis,
            )
        }
    }
}

data class PaperRunSnapshot(
    val startedAt: String,
    val finishedAt: String,
    val status: String,
    val universeSize: Int,
    val tradableQuotes: Int,
) {
    companion object {
        fun fromJson(item: JSONObject): PaperRunSnapshot? {
            val startedAt = item.stringOrNull("started_at") ?: return null
            val finishedAt = item.stringOrNull("finished_at") ?: return null
            val startedMillis = parseIsoTimestampMillis(startedAt) ?: return null
            val finishedMillis = parseIsoTimestampMillis(finishedAt) ?: return null
            if (finishedMillis < startedMillis) return null
            val status = item.stringOrNull("status") ?: return null
            if (!item.has("universe_size") || item.isNull("universe_size")) return null
            if (!item.has("tradable_quotes") || item.isNull("tradable_quotes")) return null
            val universeSize = item.optInt("universe_size", -1)
            val tradableQuotes = item.optInt("tradable_quotes", -1)
            if (universeSize < 0 || tradableQuotes < 0 || tradableQuotes > universeSize) return null
            return PaperRunSnapshot(
                startedAt = startedAt,
                finishedAt = finishedAt,
                status = status,
                universeSize = universeSize,
                tradableQuotes = tradableQuotes,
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
) {
    companion object {
        fun fromJson(item: JSONObject): PaperStrategySnapshot? {
            val version = item.stringOrNull("version") ?: return null
            val equity = item.finiteDoubleOrNull("equity") ?: return null
            val realizedPnl = item.finiteDoubleOrNull("realized_pnl") ?: return null
            val fees = item.finiteDoubleOrNull("fees") ?: return null
            val returnPct = item.finiteDoubleOrNull("return_pct") ?: return null
            if (!item.has("open_positions") || item.isNull("open_positions")) return null
            val openPositions = item.optInt("open_positions", -1)
            if (openPositions < 0) return null
            val netLiquidationEquity = if (
                item.has("net_liquidation_equity") &&
                !item.isNull("net_liquidation_equity")
            ) {
                item.finiteDoubleOrNull("net_liquidation_equity") ?: return null
            } else {
                null
            }
            return PaperStrategySnapshot(
                version = version,
                equity = equity,
                realizedPnl = realizedPnl,
                fees = fees,
                openPositions = openPositions,
                returnPct = returnPct,
                netLiquidationEquity = netLiquidationEquity,
            )
        }
    }
}

data class PaperStatusSnapshot(
    val mode: String,
    val realOrdersEnabled: Boolean,
    val latestRun: PaperRunSnapshot?,
    val strategies: List<PaperStrategySnapshot>,
) {
    companion object {
        fun fromJson(body: String): PaperStatusSnapshot? {
            val root = runCatching { JSONObject(body) }.getOrNull() ?: return null
            val mode = root.stringOrNull("mode") ?: return null
            if (!root.has("real_orders_enabled") || root.isNull("real_orders_enabled")) return null
            if (!root.has("latest_run")) return null

            val latestRun = if (root.isNull("latest_run")) {
                null
            } else {
                PaperRunSnapshot.fromJson(root.optJSONObject("latest_run") ?: return null)
                    ?: return null
            }

            val strategiesJson = root.optJSONArray("strategies") ?: return null
            val strategies = mutableListOf<PaperStrategySnapshot>()
            for (index in 0 until strategiesJson.length()) {
                val item = strategiesJson.optJSONObject(index) ?: return null
                strategies += PaperStrategySnapshot.fromJson(item) ?: return null
            }

            return PaperStatusSnapshot(
                mode = mode,
                realOrdersEnabled = root.optBoolean("real_orders_enabled", true),
                latestRun = latestRun,
                strategies = strategies,
            )
        }
    }
}

internal fun parseIsoTimestampMillis(value: String): Long? {
    val match = ISO_TIMESTAMP.matchEntire(value) ?: return null
    val base = match.groupValues[1]
    val fraction = match.groupValues[2].ifBlank { "0" }
    val zone = match.groupValues[3].let { if (it == "Z") "+00:00" else it }
    val millis = (fraction + "000").take(3)
    val normalized = "$base.$millis$zone"
    return runCatching {
        SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSSXXX", Locale.US).apply {
            isLenient = false
        }.parse(normalized)?.time
    }.getOrNull()
}

private fun JSONObject.stringOrNull(key: String): String? {
    if (!has(key) || isNull(key)) return null
    return optString(key).takeIf { it.isNotBlank() && it != "null" }
}

private fun JSONObject.finiteDoubleOrNull(key: String): Double? {
    if (!has(key) || isNull(key)) return null
    return optDouble(key, Double.NaN).takeIf { it.isFinite() }
}

private val ISO_TIMESTAMP = Regex(
    """^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:\d{2})$""",
)
