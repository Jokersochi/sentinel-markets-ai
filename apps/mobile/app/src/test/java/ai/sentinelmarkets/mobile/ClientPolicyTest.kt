package ai.sentinelmarkets.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class ClientPolicyTest {
    @Test
    fun clientRemainsPaperOnly() {
        assertEquals("paper", ClientPolicy.executionMode)
        assertFalse(ClientPolicy.realOrdersEnabled)
    }

    @Test
    fun initialShellHasNoAuthoritativeLocalData() {
        assertEquals(ConnectionState.NOT_CONNECTED, ConnectionState.entries.single())
        assertEquals(DataAvailability.UNAVAILABLE, DataAvailability.entries.single())
    }
}
