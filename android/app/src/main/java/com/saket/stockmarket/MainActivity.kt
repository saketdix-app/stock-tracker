package com.saket.stockmarket

import android.Manifest
import android.app.AlarmManager
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings as SysSettings
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlin.concurrent.thread

private val GREEN = Color(0xFF16A34A)
private val RED = Color(0xFFDC2626)
private val AMBER = Color(0xFFD97706)
private val MUTED = Color(0xFF6B7280)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        Notify.channels(this)
        Schedule.next(this)
        setContent {
            MaterialTheme(colorScheme = if (isSystemInDarkTheme()) darkColorScheme() else lightColorScheme()) { App() }
        }
    }
}

@Composable
private fun isSystemInDarkTheme() = androidx.compose.foundation.isSystemInDarkTheme()

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun App() {
    val ctx = LocalContext.current
    val snap by Hub.state().collectAsStateWithLifecycle()
    val running = snap.status != "stopped"
    var tab by rememberSaveable { mutableIntStateOf(if (SecureStore(ctx).creds.missing.isEmpty()) 0 else 3) }
    val notifPerm = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {}
    LaunchedEffect(Unit) {
        if (Build.VERSION.SDK_INT >= 33) notifPerm.launch(Manifest.permission.POST_NOTIFICATIONS)
    }
    Scaffold(
        topBar = {
            TopAppBar(title = {
                Column {
                    Text("Stock Market", fontWeight = FontWeight.Bold)
                    Text(headerLine(snap, running), fontSize = 12.sp, color = MUTED)
                }
            }, actions = {
                if (running) TextButton(onClick = { MarketService.stop(ctx) }) { Text("Stop") }
                else Button(onClick = { MarketService.start(ctx) }, enabled = SecureStore(ctx).creds.missing.isEmpty()) { Text("Start") }
                Spacer(Modifier.width(8.dp))
            })
        },
        bottomBar = {
            NavigationBar {
                listOf("Zones" to "🎯", "Picks" to "📋", "Status" to "⚙️", "Settings" to "🔑").forEachIndexed { i, (label, icon) ->
                    NavigationBarItem(selected = tab == i, onClick = { tab = i }, icon = { Text(icon, fontSize = 18.sp) },
                        label = { Text(label) })
                }
            }
        },
    ) { pad ->
        Box(Modifier.padding(pad).fillMaxSize()) {
            when (tab) {
                0 -> ZonesScreen(snap)
                1 -> PicksScreen(snap)
                2 -> StatusScreen(snap)
                else -> SettingsScreen()
            }
        }
    }
}

private fun headerLine(s: Snapshot, running: Boolean): String = when {
    !running -> "Not running · auto-start ${Schedule.nextText()} IST"
    s.status != "live" -> s.status
    else -> buildString {
        append("● Live ${s.lastPoll}")
        s.nifty?.let { append(" · NIFTY %.0f".format(it)) }
        s.niftyChg?.let { append(" (%+.2f%%)".format(it)) }
    }
}

// ---------------------------------------------------------------- zones
@Composable
fun ZonesScreen(s: Snapshot) {
    val st = Settings(LocalContext.current)
    val zones = s.zones.filter { st.shorts || it.side == "LONG" }
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item {
            Text("Signals only, not a recommendation to buy or sell. The app never places orders.",
                fontSize = 11.sp, color = MUTED, modifier = Modifier.padding(top = 8.dp))
        }
        for ((side, title, color) in listOf(Triple("LONG", "🟢 Buy zone", GREEN), Triple("SHORT", "🔴 Sell zone", RED))) {
            if (side == "SHORT" && !st.shorts) continue
            val list = zones.filter { it.side == side }
            item {
                Text("$title · ${list.count { it.exit.isEmpty() }} hold · ${list.count { it.exit.isNotEmpty() }} exited",
                    fontWeight = FontWeight.Bold, color = color, modifier = Modifier.padding(top = 8.dp))
            }
            if (list.isEmpty()) item { Text("None yet today.", color = MUTED, fontSize = 13.sp) }
            items(list, key = { it.symbol + it.side }) { ZoneCard(it) }
        }
        item {
            Text("Exit rules (first one wins): stop (moves to breakeven at 1R and to +1R at 2R), target, 15m MACD line " +
                    "back through 0, 15:15 IST time exit.", fontSize = 11.sp, color = MUTED, modifier = Modifier.padding(vertical = 12.dp))
        }
    }
}

@Composable
fun ZoneCard(t: Track) {
    val buy = t.side == "LONG"
    val held = t.exit.isEmpty()
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(t.symbol, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                Spacer(Modifier.width(6.dp))
                Text(if (buy) "▲ buy" else "▼ sell", color = if (buy) GREEN else RED, fontSize = 13.sp)
                Spacer(Modifier.weight(1f))
                Text("%+.2f%%".format(t.pnl), color = if (t.pnl >= 0) GREEN else RED, fontWeight = FontWeight.Bold)
            }
            Text("${t.time.substring(11, 16)} · in %.2f → %.2f".format(t.entry, t.exitPx ?: t.last), fontSize = 13.sp)
            Spacer(Modifier.height(4.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Chip(if (held) "HOLD" else "EXIT", if (held) GREEN else AMBER)
                Spacer(Modifier.width(8.dp))
                Text(if (held) "stop %.2f · target %.2f".format(t.trail, t.target)
                     else "${t.exit} @ %.2f, ${t.exitTime.substring(11, 16)}".format(t.exitPx ?: t.last), fontSize = 13.sp)
            }
        }
    }
}

@Composable
fun Chip(text: String, color: Color) {
    Text(text, color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.Bold,
        modifier = Modifier.background(color, RoundedCornerShape(6.dp)).padding(horizontal = 6.dp, vertical = 2.dp))
}

// ---------------------------------------------------------------- picks
@Composable
fun PicksScreen(s: Snapshot) {
    var filter by rememberSaveable { mutableStateOf("Ready + Watch") }
    var open by remember { mutableStateOf<String?>(null) }
    val list = s.picks.filter {
        when (filter) { "Ready + Watch" -> it.status == "Ready" || it.status == "Watch"; "Avoid" -> it.status == "Avoid"; else -> true }
    }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.padding(horizontal = 12.dp, vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf("Ready + Watch", "All", "Avoid").forEach {
                FilterChip(selected = filter == it, onClick = { filter = it }, label = { Text(it) })
            }
        }
        if (list.isEmpty()) Text(if (s.picks.isEmpty()) "Start the app to see picks." else "Nothing here right now.",
            color = MUTED, modifier = Modifier.padding(16.dp))
        LazyColumn(Modifier.fillMaxSize().padding(horizontal = 12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            items(list, key = { it.symbol }) { p ->
                Card(Modifier.fillMaxWidth().clickable { open = if (open == p.symbol) null else p.symbol }) {
                    Column(Modifier.padding(10.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(p.symbol, fontWeight = FontWeight.Bold)
                            Spacer(Modifier.width(6.dp))
                            Text(if (p.side == "LONG") "▲" else "▼", color = if (p.side == "LONG") GREEN else RED)
                            Spacer(Modifier.width(6.dp))
                            if (p.status.isNotEmpty()) Chip(p.status, when (p.status) { "Ready" -> GREEN; "Watch" -> AMBER; else -> MUTED })
                            Spacer(Modifier.weight(1f))
                            Text("%.0f".format(p.score), fontWeight = FontWeight.Bold)
                        }
                        Text("₹%.2f  %+.2f%%  · %s%s".format(p.ltp, p.chg, p.buildup,
                            p.oiChg?.let { " %+.1f%% OI".format(it) } ?: ""), fontSize = 13.sp)
                        if (p.stop != null && p.target != null)
                            Text("stop %.2f · target %.2f · 2R %.2f · R:R %.1f".format(p.stop, p.target, p.target2r, p.rr ?: 0.0),
                                fontSize = 12.sp, color = MUTED)
                        if (p.avoid.isNotEmpty()) Text("Avoid: ${p.avoid}", fontSize = 12.sp, color = AMBER)
                        if (open == p.symbol) {
                            Spacer(Modifier.height(4.dp))
                            Text(p.why, fontSize = 12.sp)
                            if (p.futLtp > 0) Text("Futures %.2f (%+.2f vs spot)".format(p.futLtp, p.futLtp - p.ltp), fontSize = 12.sp)
                            p.riskLot?.let { Text("Lot ${p.lot} · risk per lot ₹%.0f".format(it), fontSize = 12.sp) }
                            Text(Engine.WEIGHTS.keys.joinToString(" · ") { k -> "$k %.1f".format(Engine.WEIGHTS.getValue(k) * (p.parts[k] ?: 0.0)) },
                                fontSize = 11.sp, color = MUTED)
                        }
                    }
                }
            }
        }
    }
}

// ---------------------------------------------------------------- status
@Composable
fun StatusScreen(s: Snapshot) {
    val ctx = LocalContext.current
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text("Engine: ${if (s.status != "stopped") s.status else "not running"}", fontWeight = FontWeight.Bold)
        s.progress?.let { (d, t) ->
            Text("${s.progressText}: $d/$t", fontSize = 13.sp)
            LinearProgressIndicator(progress = { if (t > 0) d.toFloat() / t else 0f }, modifier = Modifier.fillMaxWidth())
        }
        Text("Last quote update: ${s.lastPoll.ifEmpty { "—" }} · updates: ${s.polls}")
        Text("Stocks with 15m candles: ${s.candles}/${s.total}")
        Text("Previous-day OI: ${s.prevOiSource.ifEmpty { "—" }}")
        Text("NIFTY ${s.nifty?.let { "%.0f".format(it) } ?: "—"} · India VIX ${s.vix?.let { "%.1f".format(it) } ?: "—"}")
        Text("Auto-start: ${if (Settings(ctx).autoStart) "${Schedule.nextText()} IST on weekdays, stops 15:40" else "off"}")
        HorizontalDivider()
        Text("Phone setup", fontWeight = FontWeight.Bold)
        val pm = ctx.getSystemService(PowerManager::class.java)
        if (!pm.isIgnoringBatteryOptimizations(ctx.packageName)) {
            Text("Battery optimisation can pause the app with the screen off. Allow it to run in the background:", fontSize = 13.sp)
            OutlinedButton(onClick = {
                ctx.startActivity(Intent(SysSettings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:${ctx.packageName}")))
            }) { Text("Allow background running") }
        } else Text("✓ Background running allowed", fontSize = 13.sp)
        if (Build.VERSION.SDK_INT >= 31 && !ctx.getSystemService(AlarmManager::class.java).canScheduleExactAlarms()) {
            Text("Allow alarms so the app can start itself at 09:10:", fontSize = 13.sp)
            OutlinedButton(onClick = { ctx.startActivity(Intent(SysSettings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, Uri.parse("package:${ctx.packageName}"))) }) {
                Text("Allow alarms")
            }
        } else Text("✓ 09:10 alarm allowed", fontSize = 13.sp)
        HorizontalDivider()
        Text("Recent errors", fontWeight = FontWeight.Bold)
        if (s.errors.isEmpty()) Text("None", color = MUTED) else s.errors.forEach { Text(it, fontSize = 12.sp) }
    }
}

// ---------------------------------------------------------------- settings
@Composable
fun SettingsScreen() {
    val ctx = LocalContext.current
    val store = remember { SecureStore(ctx) }
    val st = remember { Settings(ctx) }
    var saved by remember { mutableStateOf(SecureStore.FIELDS.associate { (k, _) -> k to store.has(k) }) }
    val input = remember { mutableStateMapOf<String, String>() }
    var test by remember { mutableStateOf("") }
    var confirmClear by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("Angel One SmartAPI keys", fontWeight = FontWeight.Bold)
        Text("Saved encrypted on this phone only (Android Keystore). They are sent only to Angel One's login, never " +
                "anywhere else, and are never shown again after saving. Leave a field empty to keep its saved value.",
            fontSize = 12.sp, color = MUTED)
        SecureStore.FIELDS.forEach { (k, label) ->
            OutlinedTextField(value = input[k] ?: "", onValueChange = { input[k] = it.trim() },
                label = { Text(label + if (saved[k] == true) "  ✓ saved" else "") },
                placeholder = { Text(if (saved[k] == true) "•••••• (saved)" else "") },
                singleLine = true, visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = if (k == SecureStore.MPIN) KeyboardType.NumberPassword else KeyboardType.Password),
                modifier = Modifier.fillMaxWidth())
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = {
                val bad = input[SecureStore.TOTP]?.takeIf { it.isNotEmpty() }?.let { runCatching { Totp.code(it) }.exceptionOrNull()?.message }
                if (bad != null) { test = "✗ $bad"; return@Button }
                input.forEach { (k, v) -> if (v.isNotEmpty()) store.put(k, v) }
                input.clear()
                saved = SecureStore.FIELDS.associate { (k, _) -> k to store.has(k) }
                test = "Saved."
            }) { Text("Save keys") }
            OutlinedButton(onClick = {
                test = "Testing login…"
                thread {
                    test = runCatching { Angel(store.creds).login(); "✓ Logged in to Angel One" }
                        .getOrElse { "✗ ${it.message}" }
                }
            }, enabled = saved.values.all { it }) { Text("Test login") }
        }
        if (test.isNotEmpty()) Text(test, fontSize = 13.sp)
        TextButton(onClick = { confirmClear = true }) { Text("Delete saved keys", color = RED) }
        if (confirmClear) AlertDialog(onDismissRequest = { confirmClear = false },
            title = { Text("Delete saved keys?") },
            text = { Text("All four keys are removed from this phone. You'll need to enter them again.") },
            confirmButton = { TextButton(onClick = {
                store.clearAll(); saved = SecureStore.FIELDS.associate { (k, _) -> k to false }; confirmClear = false
                MarketService.stop(ctx)
            }) { Text("Delete", color = RED) } },
            dismissButton = { TextButton(onClick = { confirmClear = false }) { Text("Cancel") } })

        HorizontalDivider()
        Text("Alerts", fontWeight = FontWeight.Bold)
        Toggle("Notify when a stock enters the buy / sell zone", st.notifyReady) { st.notifyReady = it }
        Toggle("Notify on exits", st.notifyExit) { st.notifyExit = it }
        Toggle("Show selling zone (shorts)", st.shorts) { st.shorts = it }
        Toggle("Start automatically at 09:10 on weekdays", st.autoStart) { st.autoStart = it; Schedule.next(ctx) }

        HorizontalDivider()
        Text("F&O thresholds (same as the Mac app)", fontWeight = FontWeight.Bold)
        Num("Day move ≥ %", st.pricePct) { st.pricePct = it }
        Num("Futures OI rise ≥ %", st.oiPct) { st.oiPct = it }
        Num("RSI level", st.rsiLevel) { st.rsiLevel = it }
        Num("MACD cross within last N candles", st.crossWithin.toDouble()) { st.crossWithin = it.toInt().coerceIn(1, 8) }
        Num("Refresh prices every (seconds)", st.pollSecs.toDouble()) { st.pollSecs = it.toInt().coerceIn(10, 120) }
        Toggle("Require 15m RSI past the level for Ready", st.useRsi) { st.useRsi = it }
        Toggle("Require LTP on the right side of SMA 20D for Ready", st.useSma) { st.useSma = it }
        var rule by remember { mutableStateOf(st.macdRule) }
        Text("MACD rule", fontSize = 13.sp)
        listOf("today0" to "MACD or signal line crossed 0 today", "macd0" to "MACD line crosses 0",
            "signal0" to "Signal line crosses 0", "cross" to "MACD crosses signal line").forEach { (k, label) ->
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.clickable { rule = k; st.macdRule = k }) {
                RadioButton(selected = rule == k, onClick = { rule = k; st.macdRule = k }); Text(label, fontSize = 13.sp)
            }
        }
        Text("Changes apply on the next refresh. Signals only, not a recommendation to buy or sell.", fontSize = 11.sp, color = MUTED)
    }
}

@Composable
fun Toggle(label: String, initial: Boolean, onChange: (Boolean) -> Unit) {
    var v by remember { mutableStateOf(initial) }
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
        Text(label, modifier = Modifier.weight(1f), fontSize = 14.sp)
        Switch(checked = v, onCheckedChange = { v = it; onChange(it) })
    }
}

@Composable
fun Num(label: String, initial: Double, onChange: (Double) -> Unit) {
    var text by remember { mutableStateOf(if (initial % 1.0 == 0.0) initial.toInt().toString() else initial.toString()) }
    OutlinedTextField(value = text, onValueChange = { text = it; it.toDoubleOrNull()?.let(onChange) }, label = { Text(label) },
        singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), modifier = Modifier.fillMaxWidth())
}
