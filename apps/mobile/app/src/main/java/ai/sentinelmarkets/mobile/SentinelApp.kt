package ai.sentinelmarkets.mobile

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.util.Locale

private val TerminalBackground = Color(0xFF080A0D)
private val PanelBackground = Color(0xFF11151B)
private val PanelBorder = Color(0xFF29313B)
private val PrimaryText = Color(0xFFF2F5F7)
private val SecondaryText = Color(0xFF89939E)
private val Accent = Color(0xFF69F0C2)
private val Warning = Color(0xFFFFC86A)
private val Error = Color(0xFFFF7B7B)

private val SentinelColors = darkColorScheme(
    background = TerminalBackground,
    surface = PanelBackground,
    primary = Accent,
    onBackground = PrimaryText,
    onSurface = PrimaryText,
)

@Composable
fun SentinelApp(state: MobileClientState) {
    MaterialTheme(colorScheme = SentinelColors) {
        Surface(modifier = Modifier.fillMaxSize()) {
            TerminalShell(state)
        }
    }
}

@Composable
private fun TerminalShell(state: MobileClientState) {
    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(
                Brush.verticalGradient(
                    listOf(Color(0xFF0B1116), TerminalBackground),
                ),
            )
            .padding(horizontal = 20.dp, vertical = 24.dp),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Header()
            SafetyStrip(state.connection)
            MarketPanel(state.price)
            PaperPanel(state.paperStatus)
            SessionPanel(state)
            Spacer(modifier = Modifier.height(8.dp))
            Footer(state.correlationId)
        }
    }
}

@Composable
private fun Header() {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(
                text = "SENTINEL",
                color = PrimaryText,
                fontFamily = FontFamily.Monospace,
                fontSize = 22.sp,
                fontWeight = FontWeight.Black,
                letterSpacing = 2.sp,
            )
            Text(
                text = "MARKETS AI / MOBILE",
                color = SecondaryText,
                fontFamily = FontFamily.Monospace,
                fontSize = 10.sp,
                letterSpacing = 1.2.sp,
            )
        }
        Badge(text = "PAPER ONLY", color = Accent)
    }
}

@Composable
private fun SafetyStrip(connection: ConnectionState) {
    val (label, color) = when (connection) {
        ConnectionState.CONNECTING -> "CONNECTING" to Warning
        ConnectionState.CONNECTED -> "SERVER OK" to Accent
        ConnectionState.NOT_CONFIGURED -> "NOT CONFIGURED" to Warning
        ConnectionState.AUTH_REQUIRED -> "AUTH REQUIRED" to Warning
        ConnectionState.FORBIDDEN -> "FORBIDDEN" to Error
        ConnectionState.RATE_LIMITED -> "RATE LIMITED" to Warning
        ConnectionState.UNAVAILABLE -> "UNAVAILABLE" to Warning
        ConnectionState.ERROR -> "ERROR" to Error
    }
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(Color(0xFF12191C))
            .border(1.dp, Color(0xFF243A35), RoundedCornerShape(12.dp))
            .padding(horizontal = 14.dp, vertical = 12.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(
                text = "SERVER AUTHORITY",
                color = Accent,
                fontFamily = FontFamily.Monospace,
                fontSize = 10.sp,
                fontWeight = FontWeight.Bold,
            )
            Text(
                text = "Real orders disabled by client policy",
                color = PrimaryText,
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
            )
        }
        Badge(text = label, color = color)
    }
}

@Composable
private fun MarketPanel(price: PriceSnapshot?) {
    if (price == null) {
        EmptyPanel(
            eyebrow = "MARKET INTELLIGENCE",
            title = "Server price unavailable",
            detail = "No local price or 24h change is generated. A valid authenticated Sentinel response is required.",
        )
        return
    }

    Panel(eyebrow = "MARKET INTELLIGENCE") {
        Text(
            text = "${price.symbol}  ${formatNumber(price.price)} USD",
            color = PrimaryText,
            fontSize = 20.sp,
            fontWeight = FontWeight.Bold,
        )
        Text(
            text = price.changePercent24h?.let { "24H ${formatNumber(it)}%" } ?: "24H UNKNOWN",
            color = if (price.changePercent24h == null) Warning else Accent,
            fontFamily = FontFamily.Monospace,
            fontSize = 11.sp,
            fontWeight = FontWeight.Bold,
        )
        Text(
            text = "SOURCE ${price.source} · OBSERVED ${price.observedAt}",
            color = SecondaryText,
            fontFamily = FontFamily.Monospace,
            fontSize = 9.sp,
        )
        Text(
            text = "STALE AFTER ${price.staleAfter}",
            color = SecondaryText,
            fontFamily = FontFamily.Monospace,
            fontSize = 9.sp,
        )
    }
}

@Composable
private fun PaperPanel(status: PaperStatusSnapshot?) {
    if (status == null) {
        EmptyPanel(
            eyebrow = "PAPER PERFORMANCE",
            title = "Server snapshot unavailable",
            detail = "Equity, PnL, fees and positions remain hidden until Sentinel returns a valid paper snapshot.",
        )
        return
    }

    if (status.realOrdersEnabled) {
        EmptyPanel(
            eyebrow = "PAPER PERFORMANCE",
            title = "Safety mismatch",
            detail = "The server response attempted to enable real orders. This client refuses to render it as an executable state.",
        )
        return
    }

    val strategy = status.strategies.firstOrNull()
    Panel(eyebrow = "PAPER PERFORMANCE") {
        Text(
            text = "MODE ${status.mode.uppercase()} · REAL ORDERS FALSE",
            color = Accent,
            fontFamily = FontFamily.Monospace,
            fontSize = 10.sp,
            fontWeight = FontWeight.Bold,
        )
        if (strategy == null) {
            Text(
                text = "No strategy rows returned by server.",
                color = SecondaryText,
                fontSize = 13.sp,
            )
        } else {
            Text(
                text = "${strategy.version} · EQUITY ${formatNumber(strategy.equity)} USD",
                color = PrimaryText,
                fontSize = 18.sp,
                fontWeight = FontWeight.Bold,
            )
            Text(
                text = "P/L ${formatNumber(strategy.realizedPnl)} · FEES ${formatNumber(strategy.fees)} · OPEN ${strategy.openPositions}",
                color = SecondaryText,
                fontFamily = FontFamily.Monospace,
                fontSize = 10.sp,
            )
            Text(
                text = "SERVER RETURN ${formatNumber(strategy.returnPct)}%",
                color = SecondaryText,
                fontFamily = FontFamily.Monospace,
                fontSize = 10.sp,
            )
            Text(
                text = strategy.netLiquidationEquity?.let {
                    "NET LIQUIDATION ${formatNumber(it)} USD"
                } ?: "NET LIQUIDATION UNKNOWN",
                color = if (strategy.netLiquidationEquity == null) Warning else Accent,
                fontFamily = FontFamily.Monospace,
                fontSize = 10.sp,
                fontWeight = FontWeight.Bold,
            )
        }
    }
}

@Composable
private fun SessionPanel(state: MobileClientState) {
    val detail = when (state.connection) {
        ConnectionState.NOT_CONFIGURED ->
            "Set SENTINEL_API_BASE_URL at build/deploy time. The app refuses HTTP and arbitrary provider origins."
        ConnectionState.AUTH_REQUIRED ->
            "No valid server-issued session is stored. The app will not use a local premium flag or anonymous financial authority."
        ConnectionState.CONNECTING -> "Validating the stored session with Sentinel."
        ConnectionState.CONNECTED ->
            "Authenticated subject: ${state.identity?.subject ?: "unknown"}. Session material remains encrypted with Android Keystore."
        ConnectionState.FORBIDDEN -> "The authenticated server denied this resource."
        ConnectionState.RATE_LIMITED -> "Sentinel rate limit reached; no local fallback is used."
        ConnectionState.UNAVAILABLE -> "Sentinel is unavailable; cached values are not fabricated as current."
        ConnectionState.ERROR -> "Server response failed client safety or payload validation."
    }
    EmptyPanel(
        eyebrow = "SESSION / PROVENANCE",
        title = state.connection.name.replace('_', ' '),
        detail = detail,
    )
}

@Composable
private fun Panel(eyebrow: String, content: @Composable () -> Unit) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(18.dp))
            .background(PanelBackground)
            .border(1.dp, PanelBorder, RoundedCornerShape(18.dp))
            .padding(18.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text(
            text = eyebrow,
            color = SecondaryText,
            fontFamily = FontFamily.Monospace,
            fontSize = 10.sp,
            fontWeight = FontWeight.Bold,
            letterSpacing = 1.sp,
        )
        content()
    }
}

@Composable
private fun EmptyPanel(eyebrow: String, title: String, detail: String) {
    Panel(eyebrow = eyebrow) {
        Text(
            text = title,
            color = PrimaryText,
            fontSize = 19.sp,
            fontWeight = FontWeight.Bold,
        )
        Text(
            text = detail,
            color = SecondaryText,
            fontSize = 13.sp,
            lineHeight = 19.sp,
        )
        Spacer(modifier = Modifier.height(2.dp))
        Text(
            text = "NO LOCAL FALLBACK",
            color = Accent,
            fontFamily = FontFamily.Monospace,
            fontSize = 10.sp,
            fontWeight = FontWeight.Bold,
        )
    }
}

@Composable
private fun Badge(text: String, color: Color) {
    Text(
        text = text,
        color = color,
        modifier = Modifier
            .clip(RoundedCornerShape(8.dp))
            .border(1.dp, color.copy(alpha = 0.45f), RoundedCornerShape(8.dp))
            .padding(horizontal = 9.dp, vertical = 6.dp),
        fontFamily = FontFamily.Monospace,
        fontSize = 9.sp,
        fontWeight = FontWeight.Bold,
        letterSpacing = 0.8.sp,
    )
}

@Composable
private fun Footer(correlationId: String?) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(
            text = "CLIENT TRUST: UNTRUSTED",
            color = SecondaryText,
            fontFamily = FontFamily.Monospace,
            fontSize = 9.sp,
            fontWeight = FontWeight.Bold,
        )
        Text(
            text = "Financial data must originate from Sentinel server.",
            color = SecondaryText,
            fontSize = 11.sp,
        )
        if (!correlationId.isNullOrBlank()) {
            Text(
                text = "CORRELATION $correlationId",
                color = SecondaryText,
                fontFamily = FontFamily.Monospace,
                fontSize = 9.sp,
            )
        }
    }
}

private fun formatNumber(value: Double): String = String.format(Locale.US, "%.2f", value)
