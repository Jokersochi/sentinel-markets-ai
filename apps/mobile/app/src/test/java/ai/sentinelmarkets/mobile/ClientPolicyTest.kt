package ai.sentinelmarkets.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ClientPolicyTest {
    @Test
    fun clientRemainsPaperOnly() {
        assertEquals("paper", ClientPolicy.executionMode)
        assertFalse(ClientPolicy.realOrdersEnabled)
    }

    @Test
    fun clientHasExplicitFailClosedConnectionStates() {
        assertTrue(ConnectionState.entries.contains(ConnectionState.NOT_CONFIGURED))
        assertTrue(ConnectionState.entries.contains(ConnectionState.AUTH_REQUIRED))
        assertTrue(ConnectionState.entries.contains(ConnectionState.UNAVAILABLE))
        assertTrue(ConnectionState.entries.contains(ConnectionState.ERROR))
        assertEquals(DataAvailability.UNAVAILABLE, DataAvailability.entries.first())
    }
}
