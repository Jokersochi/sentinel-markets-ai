package ai.sentinelmarkets.mobile

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.mutableStateOf
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit

class MainActivity : ComponentActivity() {
    private val executor = Executors.newSingleThreadScheduledExecutor()
    private val clientState = mutableStateOf(MobileClientState())
    private lateinit var client: SentinelApiClient
    private lateinit var loader: MobileDashboardLoader
    private var serverRefreshTask: ScheduledFuture<*>? = null
    private var freshnessTask: ScheduledFuture<*>? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val sessionStore = AndroidKeystoreSessionStore(applicationContext)
        client = SentinelApiClient(BuildConfig.SENTINEL_API_BASE_URL, sessionStore)
        loader = MobileDashboardLoader(client)

        setContent {
            SentinelApp(
                state = clientState.value,
                onSessionTokenSubmitted = ::establishSession,
                onLogout = ::clearSession,
            )
        }
    }

    override fun onStart() {
        super.onStart()
        startForegroundPolling()
    }

    override fun onStop() {
        stopForegroundPolling()
        super.onStop()
    }

    override fun onDestroy() {
        stopForegroundPolling()
        executor.shutdownNow()
        super.onDestroy()
    }

    private fun startForegroundPolling() {
        if (serverRefreshTask?.isCancelled == false || freshnessTask?.isCancelled == false) {
            return
        }
        executor.execute(::loadFromServer)
        serverRefreshTask = executor.scheduleWithFixedDelay(
            ::loadFromServer,
            SERVER_REFRESH_SECONDS,
            SERVER_REFRESH_SECONDS,
            TimeUnit.SECONDS,
        )
        freshnessTask = executor.scheduleAtFixedRate(
            {
                runOnUiThread {
                    if (!isFinishing && !isDestroyed) {
                        clientState.value =
                            clientState.value.refreshFreshness(System.currentTimeMillis())
                    }
                }
            },
            FRESHNESS_TICK_SECONDS,
            FRESHNESS_TICK_SECONDS,
            TimeUnit.SECONDS,
        )
    }

    private fun stopForegroundPolling() {
        serverRefreshTask?.cancel(false)
        freshnessTask?.cancel(false)
        serverRefreshTask = null
        freshnessTask = null
    }

    private fun establishSession(token: String) {
        if (token.isBlank()) return
        client.storeServerIssuedSession(token)
        clientState.value = MobileClientState(connection = ConnectionState.CONNECTING)
        executor.execute(::loadFromServer)
    }

    private fun clearSession() {
        client.logout()
        clientState.value = MobileClientState(connection = ConnectionState.AUTH_REQUIRED)
    }

    private fun loadFromServer() {
        val nextState = loader.load()
        runOnUiThread {
            if (!isFinishing && !isDestroyed) {
                clientState.value = nextState
            }
        }
    }

    private companion object {
        const val SERVER_REFRESH_SECONDS = 60L
        const val FRESHNESS_TICK_SECONDS = 5L
    }
}
