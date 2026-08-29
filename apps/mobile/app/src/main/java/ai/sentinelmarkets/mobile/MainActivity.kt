package ai.sentinelmarkets.mobile

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.mutableStateOf
import java.util.concurrent.Executors

class MainActivity : ComponentActivity() {
    private val executor = Executors.newSingleThreadExecutor()
    private val clientState = mutableStateOf(MobileClientState())

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val sessionStore = AndroidKeystoreSessionStore(applicationContext)
        val client = SentinelApiClient(BuildConfig.SENTINEL_API_BASE_URL, sessionStore)
        val loader = MobileDashboardLoader(client)

        executor.execute {
            val nextState = loader.load()
            runOnUiThread {
                clientState.value = nextState
            }
        }

        setContent {
            SentinelApp(clientState.value)
        }
    }

    override fun onDestroy() {
        executor.shutdownNow()
        super.onDestroy()
    }
}
