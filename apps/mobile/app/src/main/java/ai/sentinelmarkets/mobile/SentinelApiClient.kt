package ai.sentinelmarkets.mobile

import java.io.BufferedReader
import java.io.InputStream
import java.io.InputStreamReader
import java.net.URI
import javax.net.ssl.HttpsURLConnection

sealed interface ApiResult<out T> {
    data class Success<T>(val value: T, val correlationId: String?) : ApiResult<T>
    data object NotConfigured : ApiResult<Nothing>
    data object AuthRequired : ApiResult<Nothing>
    data object Forbidden : ApiResult<Nothing>
    data object RateLimited : ApiResult<Nothing>
    data object Unavailable : ApiResult<Nothing>
    data class HttpError(val statusCode: Int) : ApiResult<Nothing>
    data object NetworkError : ApiResult<Nothing>
    data object InvalidPayload : ApiResult<Nothing>
}

interface SentinelApi {
    fun validateSession(): ApiResult<AuthIdentity>
    fun getPrice(symbol: String): ApiResult<PriceSnapshot>
    fun getPaperStatus(): ApiResult<PaperStatusSnapshot>
}

class SentinelApiClient(
    rawBaseUrl: String,
    private val sessionStore: SessionStore,
) : SentinelApi {
    private val baseOrigin: URI? = ApiOriginPolicy.validate(rawBaseUrl)

    override fun validateSession(): ApiResult<AuthIdentity> =
        getParsed("/api/v1/auth/me", AuthIdentity::fromJson)

    override fun getPrice(symbol: String): ApiResult<PriceSnapshot> {
        val normalized = symbol.trim().uppercase()
        if (!normalized.matches(Regex("[A-Z0-9._-]{1,24}"))) return ApiResult.InvalidPayload
        return getParsed("/api/v1/price/$normalized", PriceSnapshot::fromJson)
    }

    override fun getPaperStatus(): ApiResult<PaperStatusSnapshot> =
        getParsed("/api/v1/paper/status", PaperStatusSnapshot::fromJson)

    fun storeServerIssuedSession(token: String) {
        sessionStore.writeToken(token)
    }

    fun logout() {
        sessionStore.clear()
    }

    fun hasSession(): Boolean = !sessionStore.readToken().isNullOrBlank()

    private fun <T> getParsed(path: String, parser: (String) -> T?): ApiResult<T> {
        return when (val response = get(path)) {
            is ApiResult.Success -> {
                val parsed = parser(response.value) ?: return ApiResult.InvalidPayload
                ApiResult.Success(parsed, response.correlationId)
            }
            ApiResult.NotConfigured -> ApiResult.NotConfigured
            ApiResult.AuthRequired -> ApiResult.AuthRequired
            ApiResult.Forbidden -> ApiResult.Forbidden
            ApiResult.RateLimited -> ApiResult.RateLimited
            ApiResult.Unavailable -> ApiResult.Unavailable
            is ApiResult.HttpError -> response
            ApiResult.NetworkError -> ApiResult.NetworkError
            ApiResult.InvalidPayload -> ApiResult.InvalidPayload
        }
    }

    private fun get(path: String): ApiResult<String> {
        val origin = baseOrigin ?: return ApiResult.NotConfigured
        val target = ApiOriginPolicy.resolveApiPath(origin, path) ?: return ApiResult.InvalidPayload
        val token = sessionStore.readToken()?.takeIf { it.isNotBlank() }
            ?: return ApiResult.AuthRequired

        val connection = runCatching { target.toURL().openConnection() as HttpsURLConnection }
            .getOrElse { return ApiResult.NetworkError }
        return try {
            connection.requestMethod = "GET"
            connection.connectTimeout = CONNECT_TIMEOUT_MS
            connection.readTimeout = READ_TIMEOUT_MS
            connection.instanceFollowRedirects = false
            connection.useCaches = false
            connection.setRequestProperty("Accept", "application/json")
            connection.setRequestProperty("Cache-Control", "no-store")
            connection.setRequestProperty("Authorization", "Bearer $token")

            val status = connection.responseCode
            val correlationId = connection.getHeaderField("X-Correlation-ID")
                ?: connection.getHeaderField("X-Request-ID")
            when (status) {
                in 200..299 -> ApiResult.Success(readLimited(connection.inputStream), correlationId)
                401 -> {
                    sessionStore.clear()
                    ApiResult.AuthRequired
                }
                403 -> ApiResult.Forbidden
                429 -> ApiResult.RateLimited
                503 -> ApiResult.Unavailable
                else -> ApiResult.HttpError(status)
            }
        } catch (_: Exception) {
            ApiResult.NetworkError
        } finally {
            connection.disconnect()
        }
    }

    private fun readLimited(stream: InputStream): String {
        BufferedReader(InputStreamReader(stream, Charsets.UTF_8)).use { reader ->
            val output = StringBuilder()
            val buffer = CharArray(4096)
            while (true) {
                val read = reader.read(buffer)
                if (read < 0) break
                if (output.length + read > MAX_RESPONSE_CHARS) {
                    throw IllegalStateException("Sentinel response exceeds client limit")
                }
                output.append(buffer, 0, read)
            }
            return output.toString()
        }
    }

    private companion object {
        const val CONNECT_TIMEOUT_MS = 8_000
        const val READ_TIMEOUT_MS = 12_000
        const val MAX_RESPONSE_CHARS = 512_000
    }
}
