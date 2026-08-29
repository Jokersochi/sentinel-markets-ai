package ai.sentinelmarkets.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ApiOriginPolicyTest {
    @Test
    fun acceptsHttpsOriginAndApiV1Paths() {
        val origin = ApiOriginPolicy.validate("https://sentinel.example")
        requireNotNull(origin)

        val resolved = ApiOriginPolicy.resolveApiPath(origin, "/api/v1/auth/me")
        requireNotNull(resolved)
        assertEquals("https", resolved.scheme)
        assertEquals("sentinel.example", resolved.host)
        assertEquals("/api/v1/auth/me", resolved.path)
    }

    @Test
    fun rejectsCleartextAndNonStandardPorts() {
        assertNull(ApiOriginPolicy.validate("http://sentinel.example"))
        assertNull(ApiOriginPolicy.validate("https://sentinel.example:8443"))
    }

    @Test
    fun rejectsEmbeddedCredentialsAndUnexpectedBasePaths() {
        assertNull(ApiOriginPolicy.validate("https://user:secret@sentinel.example"))
        assertNull(ApiOriginPolicy.validate("https://sentinel.example/provider"))
        assertNull(ApiOriginPolicy.validate("https://sentinel.example?token=value"))
    }

    @Test
    fun rejectsPathsOutsideCanonicalApiAndTraversal() {
        val origin = ApiOriginPolicy.validate("https://sentinel.example")
        requireNotNull(origin)

        assertNull(ApiOriginPolicy.resolveApiPath(origin, "/provider/v1/quote"))
        assertNull(ApiOriginPolicy.resolveApiPath(origin, "/api/v1/../admin"))
        assertTrue(ApiOriginPolicy.resolveApiPath(origin, "/api/v1/price/BTC") != null)
    }
}
