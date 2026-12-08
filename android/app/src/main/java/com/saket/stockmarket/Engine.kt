package com.saket.stockmarket

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.time.Instant
import java.time.LocalTime
import java.time.OffsetDateTime
import java.time.ZonedDateTime
import java.util.concurrent.ConcurrentHashMap
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * Phone version of the Mac app's live engine + Trade Picks (live/engine.py, live/picks.py).
 * Prices, VWAP, volume and futures OI come from Angel One quotes polled every few seconds; 15m and daily candles
 * from Angel's history API; previous-day OI and the F&O ban list from NSE's public files.
 * Differences from the Mac app: sector rotation is not available on the phone (that score part is neutral, 5 of 10),
 * and the NSE event calendar is not checked. Screening only: this app never places orders.
 */
class Stock(val u: Underlying) {
    @Volatile var ltp = 0.0
    var prevClose = 0.0; var open = 0.0; var high = 0.0; var low = 0.0; var vwap = 0.0
    var volume = 0L; private var lastCum: Long? = null
    var futLtp = 0.0; var futVolume = 0L
    val oi = HashMap<String, Long?>(); val prevOi = HashMap<String, Long?>(); val futPx = HashMap<String, Double>()
    val oiHist = ArrayDeque<Pair<Long, Long>>()
    var bars = ArrayList<Bar>(); var barsReady = false
    var feat: Feat? = null
    var hi52q = 0.0; var lo52q = 0.0
    private var macdKey: Any? = null; private var macdVal: MacdState = MacdState()

    fun onPrice(px: Double, t: Long, cum: Long?) {
        ltp = px
        var dv = 0L
        if (cum != null) {
            val prev = lastCum
            if (prev != null && cum >= prev) dv = cum - prev
            lastCum = cum; volume = cum
        }
        if (!barsReady || !sessionOpen(t)) return
        val b = bucketStart(t)
        val last = bars.lastOrNull()
        if (last != null && last.t == b) {
            last.h = max(last.h, px); last.l = min(last.l, px); last.c = px; last.v += dv
        } else if (last == null || b > last.t) {
            bars.add(Bar(b, px, px, px, px, dv))
            if (bars.size > 600) bars = ArrayList(bars.takeLast(600))
        }
    }

    fun completedCount(now: Long): Int {
        var n = bars.size
        while (n > 0 && bars[n - 1].t + 900 > now) n--
        return n
    }

    fun macdState(now: Long, within: Int, rule: String): MacdState {
        val n = completedCount(now)
        val key = listOf(n, within, rule, if (n > 0) bars[n - 1].c else null)
        if (key == macdKey) return macdVal
        var res = MacdState()
        if (n >= 35) {
            val closes = DoubleArray(n) { bars[it].c }
            val times = LongArray(n) { bars[it].t }
            val m = Ind.macd(closes)
            val cr: Ind.Cross
            val trend: String?
            if (rule == "today0") {
                cr = Ind.zeroCrossToday(m, times, within)
                trend = when {
                    m.macd[n - 1] > 0 && m.signal[n - 1] > 0 -> "BULL"
                    m.macd[n - 1] < 0 && m.signal[n - 1] < 0 -> "BEAR"
                    else -> null
                }
            } else {
                val col = when (rule) { "signal0" -> m.signal; "cross" -> m.hist; else -> m.macd }
                cr = Ind.lastCross(col, within)
                trend = if (col[n - 1] > 0) "BULL" else "BEAR"
            }
            res = MacdState(cr.side, cr.index, cr.ago, m.macd[n - 1], m.signal[n - 1], trend, Ind.rsi(closes))
        }
        macdKey = key; macdVal = res
        return res
    }

    fun oiChange(): Double? {
        val pairs = oi.keys.mapNotNull { t -> val a = oi[t]; val b = prevOi[t]; if (a != null && b != null && b > 0) a to b else null }
        if (pairs.isEmpty()) return null
        val now = pairs.sumOf { it.first }; val prev = pairs.sumOf { it.second }
        return (now - prev).toDouble() / prev * 100
    }

    fun oiChangeSince(minutes: Int): Double? {
        if (oiHist.size < 2) return null
        val (tNow, oiNow) = oiHist.last()
        val past = oiHist.lastOrNull { it.first <= tNow - minutes * 60 } ?: return null
        if (past.second == 0L) return null
        return (oiNow - past.second).toDouble() / past.second * 100
    }
}

data class MacdState(val cross: String? = null, val crossIdx: Int? = null, val crossAgo: Int? = null,
                     val macd: Double? = null, val signal: Double? = null, val trend: String? = null, val rsi: Double? = null)

/** Daily features from completed sessions (same as live/cash.py _features). */
class Feat(d: List<Bar>) {
    val prevClose = d.last().c
    val ema20: Double; val sum49: Double; val n49: Int; val sum199: Double?
    val ag: Double; val al: Double
    val high20 = d.takeLast(20).maxOf { it.h }; val low20 = d.takeLast(20).minOf { it.l }
    val hi52 = d.takeLast(252).maxOf { it.h }; val lo52 = d.takeLast(252).minOf { it.l }
    val c20 = d[max(0, d.size - 20)].c
    val ph = d.last().h; val pl = d.last().l
    val rng20 = d.takeLast(20).map { (it.h - it.l) / it.c }.average() * 100
    val base19: List<Double>? = if (d.size >= 19) d.takeLast(19).map { it.c } else null

    init {
        val c = DoubleArray(d.size) { d[it].c }
        ema20 = Ind.ema(c, 20).last()
        sum49 = c.takeLast(49).sum(); n49 = min(49, c.size)
        sum199 = if (c.size >= 199) c.takeLast(199).sum() else null
        var up = 0.0; var dn = 0.0
        for (i in 1 until c.size) {
            val x = c[i] - c[i - 1]
            if (i == 1) { up = max(x, 0.0); dn = max(-x, 0.0) } else {
                up = up * 13 / 14 + max(x, 0.0) / 14; dn = dn * 13 / 14 + max(-x, 0.0) / 14
            }
        }
        ag = up; al = dn
    }
}

data class Pick(
    val symbol: String, val side: String, val status: String, val score: Double, val ltp: Double, val chg: Double,
    val futLtp: Double, val oiChg: Double?, val buildup: String, val rsi: Double?, val stop: Double?, val target: Double?,
    val target2r: Double?, val rr: Double?, val lot: Int, val riskLot: Double?, val avoid: String, val why: String,
    val macdLine: Double?, val parts: Map<String, Double>,
)

/** A stock in the buy zone (LONG) or sell zone (SHORT), or a Watch pick, with its exit tracking. */
class Track(val time: String, val symbol: String, val side: String, val status: String, val score: Double,
            val entry: Double, val stop: Double, val target: Double, val rr: Double?, val lot: Int, val why: String) {
    var trail = stop; var exit = ""; var exitPx: Double? = null; var exitTime = ""; var pnl = 0.0; var last = entry
    var mfe = 0.0; var mae = 0.0

    fun toJson(): JSONObject = JSONObject().put("time", time).put("symbol", symbol).put("side", side)
        .put("status", status).put("score", score).put("entry", entry).put("stop", stop).put("target", target)
        .put("rr", rr ?: JSONObject.NULL).put("lot", lot).put("why", why).put("trail", trail).put("exit", exit)
        .put("exit_px", exitPx ?: JSONObject.NULL).put("exit_time", exitTime).put("pnl", pnl).put("last", last)
        .put("mfe", mfe).put("mae", mae)

    companion object {
        fun from(o: JSONObject) = Track(o.getString("time"), o.getString("symbol"), o.getString("side"),
            o.getString("status"), o.getDouble("score"), o.getDouble("entry"), o.getDouble("stop"),
            o.getDouble("target"), o.optDouble("rr").takeIf { !it.isNaN() }, o.optInt("lot"), o.optString("why")).apply {
            trail = o.optDouble("trail", stop); exit = o.optString("exit"); exitPx = o.optDouble("exit_px").takeIf { !it.isNaN() }
            exitTime = o.optString("exit_time"); pnl = o.optDouble("pnl", 0.0); last = o.optDouble("last", entry)
            mfe = o.optDouble("mfe", 0.0); mae = o.optDouble("mae", 0.0)
        }
    }
}

data class Snapshot(
    val status: String = "stopped", val progress: Pair<Int, Int>? = null, val progressText: String = "",
    val lastPoll: String = "", val polls: Int = 0, val picks: List<Pick> = emptyList(), val zones: List<Track> = emptyList(),
    val errors: List<String> = emptyList(), val prevOiSource: String = "", val nifty: Double? = null,
    val niftyChg: Double? = null, val vix: Double? = null, val ready: Int = 0, val candles: Int = 0, val total: Int = 0,
)

sealed class Event {
    data class Ready(val t: Track) : Event()
    data class Exit(val t: Track) : Event()
}

const val SESSION_START = 9 * 3600 + 15 * 60
const val SESSION_END = 15 * 3600 + 30 * 60
fun secOfDay(t: Long) = ((t + 19800) % 86400).toInt()
fun sessionOpen(t: Long): Boolean {
    val z = Instant.ofEpochSecond(t).atZone(IST)
    return z.dayOfWeek.value <= 5 && secOfDay(t) in SESSION_START until SESSION_END
}
fun bucketStart(t: Long): Long {
    val sod = secOfDay(t)
    return t - sod + SESSION_START + ((sod - SESSION_START) / 900) * 900
}

class Engine(private val ctx: Context, private val _state: MutableStateFlow<Snapshot>, private val onEvent: (Event) -> Unit) {
    private val settings = Settings(ctx)
    private val dir: File = ctx.filesDir
    private val stocks = LinkedHashMap<String, Stock>()
    private val byToken = HashMap<String, Pair<Stock, String>>()   // "NSE:token" / "NFO:token"
    private val errors = ArrayDeque<String>()
    private var api: Angel? = null
    @Volatile private var running = false
    private var status = "starting"; private var progress: Pair<Int, Int>? = null; private var progressText = ""
    private var polls = 0; private var lastPoll = ""; private var prevOiSource = ""
    private var nifty: Double? = null; private var niftyChg: Double? = null; private var vix: Double? = null
    private var ban: Set<String> = emptySet()
    private var picks: List<Pick> = emptyList()
    private val track = LinkedHashMap<String, Track>()
    private val trackFile get() = File(dir, "picks_${todayIst()}.json")
    private val lock = Any()

    fun start() {
        running = true
        publish()
        Thread({ runCatching { main() }.onFailure { e -> status = "error"; err("Startup failed: ${e.message}"); publish() } },
            "engine").start()
    }

    fun stop() { running = false; status = "stopped"; publish() }

    private fun err(m: String) {
        synchronized(errors) {
            errors.addFirst("${ZonedDateTime.now(IST).toLocalTime().withNano(0)}  $m")
            while (errors.size > 30) errors.removeLast()
        }
    }

    private fun step(s: String) { status = s; publish() }

    private fun main() {
        val creds = SecureStore(ctx).creds
        if (creds.missing.isNotEmpty()) throw IOException("add in Settings: " + creds.missing.joinToString())
        loadTrack()
        step("Logging in to Angel One")
        api = Angel(creds).also { it.login() }
        step("Loading F&O instruments")
        for (u in Universe.load(dir)) {
            val s = Stock(u); stocks[u.name] = s
            byToken["NSE:${u.eqToken}"] = s to "EQ"
            u.futures.forEach { f -> byToken["NFO:${f.token}"] = s to f.token; s.oi[f.token] = null }
        }
        step("Fetching quotes")
        poll()
        step("Loading previous-day OI (NSE bhavcopy)")
        runCatching {
            val (d, m) = Nse.prevFuturesOi()
            for (s in stocks.values) for (f in s.u.futures) m["${s.u.name}|${f.expiry}"]?.let { s.prevOi[f.token] = it }
            prevOiSource = if (d != null) "NSE bhavcopy $d" else ""
        }.onFailure { err("NSE bhavcopy: ${it.message}") }
        runCatching { ban = Nse.banList() }.onFailure { err("Ban list: ${it.message}") }
        status = "live"
        Thread({ pollLoop() }, "poll").start()
        loadCandles()
        if (prevOiSource.isEmpty()) prevOiFallback()
    }

    // ------------------------------------------------------------------ quotes
    private fun pollLoop() {
        while (running) {
            val t0 = System.currentTimeMillis()
            try {
                poll()
                evaluate()
            } catch (e: Exception) {
                err("Quotes: ${e.message}")
                val m = (e.message ?: "").lowercase()
                if ("token" in m || "session" in m || "unauthor" in m || "401" in m) {
                    runCatching { api?.login(); err("Logged in to Angel One again") }
                        .onFailure { err("Re-login failed: ${it.message}") }
                }
            }
            publish()
            val wait = settings.pollSecs * 1000L - (System.currentTimeMillis() - t0)
            if (wait > 0) Thread.sleep(wait)
        }
    }

    private fun poll() {
        val a = api ?: return
        val now = System.currentTimeMillis() / 1000
        val eq = stocks.values.map { it.u.eqToken }
        val fut = stocks.values.flatMap { s -> s.u.futures.map { it.token } }
        for (q in a.quotes("NSE", eq + listOf(NIFTY, VIX))) {
            val tok = q.optString("symbolToken")
            when (tok) {
                NIFTY -> { nifty = q.optDouble("ltp"); niftyChg = q.optDouble("percentChange"); continue }
                VIX -> { vix = q.optDouble("ltp"); continue }
            }
            val s = byToken["NSE:$tok"]?.first ?: continue
            synchronized(lock) {
                s.prevClose = q.optDouble("close", s.prevClose); s.open = q.optDouble("open", 0.0)
                s.high = q.optDouble("high", 0.0); s.low = q.optDouble("low", 0.0); s.vwap = q.optDouble("avgPrice", 0.0)
                s.hi52q = q.optDouble("52WeekHigh", 0.0); s.lo52q = q.optDouble("52WeekLow", 0.0)
                val px = q.optDouble("ltp", 0.0)
                if (px > 0) s.onPrice(px, now, q.optLong("tradeVolume"))
            }
        }
        for (q in a.quotes("NFO", fut)) {
            val (s, tok) = byToken["NFO:${q.optString("symbolToken")}"] ?: continue
            synchronized(lock) {
                s.oi[tok] = q.optLong("opnInterest")
                val px = q.optDouble("ltp", 0.0)
                if (px > 0) s.futPx[tok] = px
                if (tok == s.u.futures.first().token) { s.futLtp = px; s.futVolume = q.optLong("tradeVolume") }
            }
        }
        for (s in stocks.values) {
            val tot = s.oi.values.filterNotNull().sum()
            if (tot > 0 && (s.oiHist.isEmpty() || now - s.oiHist.last().first >= 60)) {
                s.oiHist.addLast(now to tot); if (s.oiHist.size > 400) s.oiHist.removeFirst()
            }
        }
        polls++; lastPoll = ZonedDateTime.now(IST).toLocalTime().withNano(0).toString()
    }

    // ------------------------------------------------------------------ candles
    private fun parseBars(a: JSONArray): List<Bar> = (0 until a.length()).mapNotNull { i ->
        val r = a.optJSONArray(i) ?: return@mapNotNull null
        Bar(OffsetDateTime.parse(r.getString(0)).toEpochSecond(), r.getDouble(1), r.getDouble(2), r.getDouble(3),
            r.getDouble(4), r.optLong(5))
    }

    private fun loadCandles() {
        val a = api ?: return
        val dailyFile = File(dir, "daily_${todayIst()}.json")
        val dailyCache = runCatching { JSONObject(dailyFile.readText()) }.getOrDefault(JSONObject())
        dir.listFiles { f -> f.name.startsWith("daily_") && f.name != dailyFile.name }?.forEach { it.delete() }
        val names = stocks.keys.toList()
        var done = 0
        progressText = "Loading candles"
        val today = Ind.dayOf(System.currentTimeMillis() / 1000)
        for (pass in 0 until 3) {
            val failed = ArrayList<String>()
            for (name in names) {
                if (!running) return
                val s = stocks.getValue(name)
                if (s.barsReady && s.feat != null) continue
                try {
                    if (s.feat == null) {
                        val raw = dailyCache.optJSONArray(name) ?: a.candles("NSE", s.u.eqToken, "ONE_DAY", 400).also {
                            dailyCache.put(name, it)
                            if (done % 20 == 0) dailyFile.writeText(dailyCache.toString())
                        }
                        val d = parseBars(raw).filter { Ind.dayOf(it.t) < today }
                        if (d.size >= 21) s.feat = Feat(d)
                    }
                    if (!s.barsReady) {
                        val hist = parseBars(a.candles("NSE", s.u.eqToken, "FIFTEEN_MINUTE", 7))
                        if (hist.isNotEmpty()) synchronized(lock) {
                            val live = s.bars.filter { it.t > hist.last().t }
                            s.bars = ArrayList(hist + live); s.barsReady = true
                        }
                    }
                    done++
                } catch (e: Exception) {
                    if ("invalid" in (e.message ?: "").lowercase()) runCatching { a.login() }
                    failed.add(name)
                }
                progress = done to names.size
            }
            dailyFile.writeText(dailyCache.toString())
            if (failed.isEmpty()) break
            Thread.sleep(30000)
        }
        val miss = names.count { !stocks.getValue(it).barsReady }
        if (miss > 0) err("Candles unavailable for $miss stocks")
        progress = null; progressText = ""
    }

    private fun prevOiFallback() {
        val a = api ?: return
        val today = todayIst().toString()
        progressText = "Previous-day OI (Angel fallback)"
        val toks = stocks.values.flatMap { s -> s.u.futures.map { s to it.token } }
        toks.forEachIndexed { i, (s, tok) ->
            if (!running) return
            runCatching {
                val rows = a.oiData(tok, 12)
                val prev = (0 until rows.length()).map { rows.getJSONObject(it) }.filter { it.optString("time").take(10) < today }
                prev.lastOrNull()?.let { s.prevOi[tok] = it.optLong("oi") }
            }
            progress = i + 1 to toks.size
        }
        prevOiSource = "Angel OI history"; progress = null; progressText = ""
    }

    // ------------------------------------------------------------------ picks (live/picks.py)
    private fun momScore(s: Stock, chg: Double, vwapPct: Double?): Double? {
        if (abs(chg) > 20) return null
        val ltp = s.ltp
        val hi = if (s.high > 0) s.high else ltp; val lo = if (s.low > 0) s.low else ltp
        val rng = if (hi > lo) (ltp - lo) / (hi - lo) else 0.5
        val rs = niftyChg?.takeIf { !it.isNaN() }?.let { chg - it }
        var trend: Double? = null; var rsi: Double? = null; var ret20: Double? = null
        s.feat?.let { f ->
            val a = 2.0 / 21
            val ema20 = f.ema20 * (1 - a) + ltp * a
            val dma50 = (f.sum49 + ltp) / (f.n49 + 1)
            val dma200 = f.sum199?.let { (it + ltp) / 200 }
            val ch = ltp - f.prevClose
            val ag = (f.ag * 13 + max(ch, 0.0)) / 14; val al = (f.al * 13 + max(-ch, 0.0)) / 14
            rsi = if (al == 0.0) 100.0 else 100 - 100 / (1 + ag / al)
            ret20 = (ltp / f.c20 - 1) * 100
            val parts = mutableListOf(if (ltp > ema20) 1 else -1, if (ltp > dma50) 1 else -1)
            if (dma200 != null) parts.add(if (ltp > dma200) 1 else -1)
            trend = parts.average()
        }
        return 20 * clip(chg / 3) + 15 * clip(rs?.div(2)) + 15 * clip(vwapPct) + 20 * (trend ?: 0.0) +
                10 * clip(((rsi ?: 50.0) - 50) / 20) + 10 * clip(ret20?.div(10)) + 10 * (2 * rng - 1)
    }

    private class Ctx(val chg: Double, val oiChg: Double?, val oi45: Double?, val m: MacdState, val vwapPct: Double?,
                      val rvol: Double?, val mom: Double?, val disp: Double?, val smaPct: Double?)

    private fun scoreSide(d: Int, c: Ctx): Pair<Double, Map<String, Double>> {
        val priceDir = if (c.chg > 0) 1 else if (c.chg < 0) -1 else 0
        val build = when {
            c.oiChg != null && c.oiChg > 0 && priceDir == d ->
                0.7 * clip(c.oiChg / settings.oiPct, 0.0, 1.0) + 0.3 * clip((c.oi45 ?: 0.0) / 1.0, 0.0, 1.0)
            c.oiChg != null && c.oiChg < 0 && priceDir == d -> 0.35
            else -> 0.0
        }
        val want = if (d == 1) "BULL" else "BEAR"
        val fresh = c.m.cross == want
        val macd = if (fresh) 1.0 else if (c.m.trend == want) 0.4 else 0.0
        val vw = c.vwapPct
        val vwap = if (vw == null) 0.5 else if (d * vw > 0) 0.5 + 0.5 * clip(d * vw / 0.5, 0.0, 1.0) else 0.0
        val rvol = if (c.rvol == null) 0.5 else clip((c.rvol - 0.8) / 0.7, 0.0, 1.0)
        val disp = if (c.disp != null) clip(d * c.disp / 0.75, 0.0, 1.0) else clip(d * c.chg / settings.pricePct, 0.0, 1.0)
        val trend = if (c.mom == null) 0.5 else clip(d * c.mom / 50, 0.0, 1.0)
        val sector = 0.5  // sector rotation is not available on the phone
        val nc = niftyChg?.takeIf { !it.isNaN() }
        var market = if (nc == null) 0.5 else if (d * nc > 0.3) 1.0 else if (abs(nc) <= 0.3) 0.5 else 0.0
        if ((vix ?: 0.0) > 20) market *= 0.5
        val lvl = settings.rsiLevel
        val r = c.m.rsi
        val rsi = if (r == null) 0.5 else clip(d * (r - 50) / (lvl - 50), 0.0, 1.0)
        val rsiOk = r != null && (if (d == 1) r >= lvl else r <= 100 - lvl)
        val sp = c.smaPct
        val sma = if (sp == null) 0.5 else if (d * sp > 0) 0.6 + 0.4 * clip(d * sp / 2, 0.0, 1.0) else 0.0
        val smaOk = sp != null && d * sp > 0
        val parts = mapOf("buildup" to build, "macd" to macd, "rsi" to rsi, "sma" to sma, "vwap" to vwap, "rvol" to rvol,
            "disp" to disp, "trend" to trend, "sector" to sector, "market" to market)
        val score = parts.entries.sumOf { WEIGHTS.getValue(it.key) * it.value }
        return score to (parts + mapOf("fresh" to if (fresh) 1.0 else 0.0, "rsi_ok" to if (rsiOk) 1.0 else 0.0,
            "sma_ok" to if (smaOk) 1.0 else 0.0))
    }

    private fun compute(): List<Pick> {
        val nowZ = ZonedDateTime.now(IST)
        val now = nowZ.toEpochSecond()
        val within = settings.crossWithin
        val rule = settings.macdRule
        val t = nowZ.toLocalTime()
        val weekday = nowZ.dayOfWeek.value <= 5
        val inWindow = weekday && !t.isBefore(LocalTime.of(9, 30)) && !t.isAfter(LocalTime.of(14, 45))
        val frac = if (weekday) min(max((secOfDay(now) - SESSION_START) / (375.0 * 60), 0.05), 1.0) else 1.0
        val out = ArrayList<Pick>()
        for (s in stocks.values) {
            if (s.ltp <= 0 || s.prevClose <= 0) continue
            synchronized(lock) {
                val chg = (s.ltp / s.prevClose - 1) * 100
                val oiChg = s.oiChange()
                val n = s.completedCount(now)
                val bars = s.bars.subList(0, n).toList()
                val m = if (s.barsReady) s.macdState(now, within, rule) else MacdState()
                val idx = m.crossIdx ?: (n - 1)
                val f = s.feat
                val sma20 = f?.base19?.let { (it.sum() + s.ltp) / 20 }
                val fromOpen = if (s.open > 0) (s.ltp / s.open - 1) * 100 else null
                val disp = if (fromOpen != null && f != null && f.rng20 > 0) fromOpen / f.rng20 else null
                val lv = ArrayList<String>()
                val hi = max(if (s.high > 0) s.high else s.ltp, s.ltp); val lo = min(if (s.low > 0) s.low else s.ltp, s.ltp)
                if (f != null) {
                    if (s.ltp > f.ph) lv.add("above PDH") else if (hi > f.ph) lv.add("swept PDH")
                    if (s.ltp < f.pl) lv.add("below PDL") else if (lo < f.pl) lv.add("swept PDL")
                }
                val vwapPct = if (s.vwap > 0) (s.ltp / s.vwap - 1) * 100 else null
                val c = Ctx(chg, oiChg, s.oiChangeSince(45), m, vwapPct,
                    if (idx >= 0 && bars.isNotEmpty()) Ind.slotRvol(bars, idx) else null,
                    momScore(s, chg, vwapPct), disp, sma20?.let { (s.ltp / it - 1) * 100 })
                val (sl, pl) = scoreSide(1, c); val (ss, ps) = scoreSide(-1, c)
                val (d, score, parts) = if (sl >= ss) Triple(1, sl, pl) else Triple(-1, ss, ps)
                val atr = Ind.atr(bars)
                var stop: Double? = null; var target: Double? = null; var rr: Double? = null
                if (atr != null && bars.isNotEmpty()) {
                    val recent = bars.takeLast(6)
                    val swing = if (d == 1) recent.minOf { it.l } else recent.maxOf { it.h }
                    val dist = min(max(d * (s.ltp - swing) + 0.1 * atr, 0.75 * atr), 2.5 * atr)
                    stop = s.ltp - d * dist
                    val cands = if (d == 1) listOf(s.high, f?.ph, f?.high20, f?.hi52 ?: s.hi52q)
                                else listOf(s.low, f?.pl, f?.low20, f?.lo52 ?: s.lo52q)
                    val ahead = cands.filterNotNull().filter { it > 0 && d * (it - s.ltp) >= atr }
                    target = if (ahead.isNotEmpty()) (if (d == 1) ahead.min() else ahead.max()) else s.ltp + d * 3 * atr
                    rr = abs(target - s.ltp) / dist
                }
                val lot = s.u.lot
                val build = when {
                    oiChg == null -> "—"
                    chg >= 0 -> if (oiChg > 0) "Long build-up" else "Short covering"
                    else -> if (oiChg > 0) "Short build-up" else "Long unwinding"
                }
                val avoid = ArrayList<String>()
                if (s.u.name in ban) avoid.add("F&O ban")
                if (abs(chg) > 20) avoid.add("split/bonus?")
                val turnover = if (s.futVolume > 0) s.futVolume * (if (s.futLtp > 0) s.futLtp else s.ltp) / 1e7 / max(frac, 0.05) else null
                if (turnover != null && turnover < MIN_TURNOVER_CR) avoid.add("thin futures (₹${turnover.toInt()} cr pace)")
                if (rr != null && rr < MIN_RR) avoid.add("R:R %.1f".format(rr))
                if (bars.size < 35) avoid.add("not enough candles")
                val strong = build == (if (d == 1) "Long build-up" else "Short build-up")
                val gates = (!settings.useRsi || parts["rsi_ok"] == 1.0) && (!settings.useSma || parts["sma_ok"] == 1.0)
                val fresh = parts["fresh"] == 1.0
                val status = when {
                    avoid.isNotEmpty() -> "Avoid"
                    score >= READY && fresh && strong && gates -> if (inWindow) "Ready" else "Watch"
                    score >= WATCH -> "Watch"
                    else -> ""
                }
                val why = ArrayList<String>()
                oiChg?.let { why.add("$build %+.1f%% OI".format(it)) }
                c.oi45?.let { if (abs(it) >= 0.3) why.add("OI %+.1f%% in 45m".format(it)) }
                if (fresh) why.add("MACD ${if (d == 1) "↑" else "↓"} 0, ${m.crossAgo} bar(s) ago")
                m.rsi?.let { why.add("RSI %.0f".format(it)) }
                c.smaPct?.let { why.add("${if (it > 0) "above" else "below"} SMA 20D %+.1f%%".format(it)) }
                if (disp != null && abs(disp) >= 0.3) why.add("displacement %+.1fx range".format(disp))
                if (lv.isNotEmpty()) why.add(lv.joinToString())
                vwapPct?.let { why.add("${if (it > 0) "above" else "below"} VWAP %+.2f%%".format(it)) }
                c.rvol?.let { why.add("RVOL %.1fx".format(it)) }
                if (status == "Watch" && fresh && strong && score >= READY && !inWindow && gates) why.add("outside 09:30-14:45 entry window")
                out.add(Pick(s.u.name, if (d == 1) "LONG" else "SHORT", status, (score * 10).toLong() / 10.0, s.ltp, chg,
                    s.futLtp, oiChg, build, m.rsi, stop, target, stop?.let { s.ltp + 2 * (s.ltp - it) }, rr, lot,
                    stop?.let { abs(s.ltp - it) * lot }, avoid.joinToString(), why.joinToString("; "), m.macd, parts))
            }
        }
        val order = mapOf("Ready" to 0, "Watch" to 1, "" to 2, "Avoid" to 3)
        return out.sortedWith(compareBy({ order[it.status] }, { -it.score }))
    }

    // ------------------------------------------------------------------ zones + exits
    private fun exitCheck(t: Track, px: Double, d: Int, mline: Double?, now: ZonedDateTime) {
        if (t.exit.isNotEmpty()) return
        val risk = abs(t.entry - t.stop).takeIf { it > 0 }
        val gain = d * (px - t.entry)
        if (risk != null) {
            if (gain >= 2 * risk) {
                val lvl = t.entry + d * risk
                if (d * (lvl - t.trail) > 0) t.trail = lvl
            } else if (gain >= risk && d * (t.entry - t.trail) > 0) t.trail = t.entry
        }
        t.pnl = gain / t.entry * 100
        val entryAt = ZonedDateTime.parse(t.time)
        val reason = when {
            d * (px - t.trail) <= 0 -> if (t.trail == t.stop) "stop" else if (t.trail == t.entry) "breakeven stop" else "trailing stop"
            d * (px - t.target) >= 0 -> "target"
            mline != null && d * mline < 0 && now.toEpochSecond() - entryAt.toEpochSecond() >= 900 -> "MACD reversed"
            !now.toLocalTime().isBefore(LocalTime.of(15, 15)) || entryAt.toLocalDate().isBefore(now.toLocalDate()) -> "15:15 time exit"
            else -> ""
        }
        if (reason.isNotEmpty()) {
            t.exit = reason; t.exitPx = px; t.exitTime = now.toString()
            if (t.status == "Ready") onEvent(Event.Exit(t))
        }
    }

    private fun trackUpdate(rows: List<Pick>) {
        val now = ZonedDateTime.now(IST)
        for (r in rows) {
            if ((r.status != "Ready" && r.status != "Watch") || r.stop == null || r.target == null) continue
            val key = "${r.symbol}|${r.side}|${r.status}"
            if (key !in track) {
                val t = Track(now.toString(), r.symbol, r.side, r.status, r.score, r.ltp, r.stop, r.target, r.rr, r.lot, r.why)
                track[key] = t
                if (r.status == "Ready") onEvent(Event.Ready(t))
            }
        }
        val price = rows.associate { it.symbol to it.ltp }
        val mline = rows.associate { it.symbol to it.macdLine }
        for (t in track.values) {
            val px = price[t.symbol] ?: continue
            val d = if (t.side == "LONG") 1 else -1
            val mv = d * (px / t.entry - 1) * 100
            t.last = px; t.mfe = max(t.mfe, mv); t.mae = min(t.mae, mv)
            exitCheck(t, px, d, mline[t.symbol], now)
        }
        saveTrack()
    }

    private var lastSave = 0L
    private fun saveTrack(force: Boolean = false) {
        if (!force && System.currentTimeMillis() - lastSave < 30000) return
        val o = JSONObject(); track.forEach { (k, v) -> o.put(k, v.toJson()) }
        trackFile.writeText(o.toString()); lastSave = System.currentTimeMillis()
    }

    private fun loadTrack() {
        runCatching {
            val o = JSONObject(trackFile.readText())
            o.keys().forEach { k -> track[k] = Track.from(o.getJSONObject(k)) }
        }
        dir.listFiles { f -> f.name.startsWith("picks_") && f.lastModified() < System.currentTimeMillis() - 30L * 86400000 }
            ?.forEach { it.delete() }
    }

    private fun evaluate() {
        val rows = compute()
        picks = rows
        if (status == "live") trackUpdate(rows)
    }

    private fun publish() {
        val zones = track.values.filter { it.status == "Ready" }.sortedWith(compareBy({ it.exit.isNotEmpty() }, { it.time }))
        _state.value = Snapshot(status, progress, progressText, lastPoll, polls, picks, zones,
            synchronized(errors) { errors.toList() }, prevOiSource, nifty, niftyChg, vix,
            picks.count { it.status == "Ready" }, stocks.values.count { it.barsReady }, stocks.size)
    }

    companion object {
        const val NIFTY = "99926000"; const val VIX = "99926017"
        val WEIGHTS = mapOf("buildup" to 20, "macd" to 15, "rsi" to 10, "sma" to 10, "vwap" to 5, "rvol" to 10,
            "disp" to 10, "trend" to 5, "sector" to 10, "market" to 5)
        const val READY = 65.0; const val WATCH = 45.0; const val MIN_RR = 1.5; const val MIN_TURNOVER_CR = 25.0
    }
}
