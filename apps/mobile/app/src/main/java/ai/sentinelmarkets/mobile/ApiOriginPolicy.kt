package ai.sentinelmarkets.mobile

import java.net.URI

object ApiOriginPolicy {
    fun validate(rawBaseUrl: String): URI? {
        if (rawBaseUrl.isBlank()) return null
        val uri = runCatching { URI(rawBaseUrl.trim()) }.getOrNull() ?: return null
        if (!uri.scheme.equals("https", ignoreCase = true)) return null
        if (uri.host.isNullOrBlank()) return null
        if (uri.userInfo != null || uri.query != null || uri.fragment != null) return null
        if (uri.port !in listOf(-1, 443)) return null
        if (uri.path !in listOf("", "/")) return null
        return URI("https", null, uri.host.lowercase(), uri.port, "/", null, null)
    }

    fun resolveApiPath(base: URI, path: String): URI? {
        if (!path.startsWith("/api/v1/")) return null
        if (
            path.contains("..") ||
            path.contains("\\") ||
            path.contains("?") ||
            path.contains("#") ||
            path.contains("%")
        ) {
            return null
        }
        val resolved = runCatching { base.resolve(path) }.getOrNull() ?: return null
        if (!resolved.scheme.equals("https", ignoreCase = true)) return null
        if (!resolved.host.equals(base.host, ignoreCase = true)) return null
        if (resolved.port != base.port) return null
        if (resolved.userInfo != null || resolved.query != null || resolved.fragment != null) return null
        if (!resolved.path.startsWith("/api/v1/")) return null
        return resolved
    }
}
