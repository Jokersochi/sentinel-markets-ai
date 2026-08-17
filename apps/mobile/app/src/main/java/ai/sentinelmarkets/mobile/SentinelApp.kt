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
import androidx.compose.foundation.shape.RoundedCornerShape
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

private val TerminalBackground = Color(0xFF080A0D)
private val PanelBackground = Color(0xFF11151B)
private val PanelBorder = Color(0xFF29313B)
private val PrimaryText = Color(0xFFF2F5F7)
private val SecondaryText = Color(0xFF89939E)
private val Accent = Color(0xFF69F0C2)
private val Warning = Color(0xFFFFC86A)

private val SentinelColors = darkColorScheme(
    background = TerminalBackground,
    surface = PanelBackground,
    primary = Accent,
    onBackground = PrimaryText,
    onSurface = PrimaryText,
)

@Composable
fun SentinelApp() {
    MaterialTheme(colorScheme = SentinelColors) {
        Surface(modifier = Modifier.fillMaxSize()) {
            TerminalShell()
        }
    }
}

@Composable
private fun TerminalShell() {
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
            modifier = Modifier.fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Header()
            SafetyStrip()
            EmptyPanel(
                eyebrow = "MARKET INTELLIGENCE",
                title = "Data unavailable",
                detail = "The clean client is not connected to Sentinel API yet. No local market values are generated.",
            )
            EmptyPanel(
                eyebrow = "PAPER PERFORMANCE",
                title = "No server snapshot",
                detail = "ROI, PnL and ledger values will appear only after they are received from the canonical server.",
            )
            Spacer(modifier = Modifier.weight(1f))
            Footer()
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
private fun SafetyStrip() {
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
                text = "Real orders disabled",
                color = PrimaryText,
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
            )
        }
        Badge(text = "OFFLINE", color = Warning)
    }
}

@Composable
private fun EmptyPanel(eyebrow: String, title: String, detail: String) {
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
private fun Footer() {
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
    }
}
