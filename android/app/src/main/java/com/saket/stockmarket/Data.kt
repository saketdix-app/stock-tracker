package com.saket.stockmarket

import android.util.JsonReader
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.zip.ZipInputStream

val IST: ZoneId = ZoneId.of("Asia/Kolkata")
fun todayIst(): LocalDate = LocalDate.now(IST)

data class Fut(val token: String, val symbol: String, val expiry: String, val lot: Int)
data class Underlying(val name: String, val eqToken: String, val futures: List<Fut>) {
    val lot get() = futures.firstOrNull()?.lot ?: 0
}

/** F&O stocks (NSE equity + the next 2 monthly futures) from Angel One's public instrument master, cached daily. */
object Universe {
    private const val MASTER = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
    private val EXP = java.time.format.DateTimeFormatterBuilder().parseCaseInsensitive()
        .appendPattern("ddMMMyyyy").toFormatter(Locale.ENGLISH)

    fun load(dir: File, expiries: Int = 2): List<Underlying> {
        val cache = File(dir, "universe.json")
        val today = todayIst().toString()
        if (cache.exists()) {
            runCatching {
                val j = JSONObject(cache.readText())
                if (j.getString("date") == today) return parse(j.getJSONArray("stocks"))
            }
        }
        val eq = HashMap<String, String>()
        val futs = HashMap<String, MutableList<Fut>>()
        val now = todayIst()
        val c = URL(MASTER).openConnection() as HttpURLConnection
        c.connectTimeout = 20000; c.readTimeout = 120000
        JsonReader(c.inputStream.bufferedReader()).use { r ->
            r.beginArray()
            while (r.hasNext()) {
                var token = ""; var symbol = ""; var name = ""; var expiry = ""; var lot = ""; var type = ""; var seg = ""
                r.beginObject()
                while (r.hasNext()) {
                    when (r.nextName()) {
                        "token" -> token = r.nextString(); "symbol" -> symbol = r.nextString()
                        "name" -> name = r.nextString(); "expiry" -> expiry = r.nextString()
                        "lotsize" -> lot = r.nextString(); "instrumenttype" -> type = r.nextString()
                        "exch_seg" -> seg = r.nextString()
                        else -> r.skipValue()
                    }
                }
                r.endObject()
                if (seg == "NSE" && symbol.endsWith("-EQ")) eq[symbol.dropLast(3)] = token
                else if (seg == "NFO" && type == "FUTSTK") {
                    val exp = runCatching { LocalDate.parse(expiry, EXP) }.getOrNull()
                    if (exp != null && !exp.isBefore(now))
                        futs.getOrPut(name) { ArrayList() }.add(Fut(token, symbol, exp.toString(), lot.toDouble().toInt()))
                }
            }
            r.endArray()
        }
        val out = futs.keys.sorted().filter { it in eq && "NSETEST" !in it }.map { n ->
            Underlying(n, eq.getValue(n), futs.getValue(n).sortedBy { it.expiry }.take(expiries))
        }
        val arr = JSONArray()
        out.forEach { u ->
            arr.put(JSONObject().put("name", u.name).put("eq", u.eqToken).put("futures", JSONArray().apply {
                u.futures.forEach { put(JSONObject().put("t", it.token).put("s", it.symbol).put("e", it.expiry).put("l", it.lot)) }
            }))
        }
        cache.writeText(JSONObject().put("date", today).put("stocks", arr).toString())
        return out
    }

    private fun parse(a: JSONArray): List<Underlying> = (0 until a.length()).map { i ->
        val o = a.getJSONObject(i)
        val f = o.getJSONArray("futures")
        Underlying(o.getString("name"), o.getString("eq"), (0 until f.length()).map { k ->
            val x = f.getJSONObject(k); Fut(x.getString("t"), x.getString("s"), x.getString("e"), x.getInt("l"))
        })
    }
}

/** NSE public files: previous-day futures OI (F&O bhavcopy) and the F&O ban list. */
object Nse {
    private const val UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Mobile Safari/537.36"
    private const val BHAV = "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_%s_F_0000.csv.zip"
    private const val BAN = "https://nsearchives.nseindia.com/content/fo/fo_secban.csv"

    private fun get(url: String): ByteArray? {
        val c = URL(url).openConnection() as HttpURLConnection
        c.setRequestProperty("User-Agent", UA)
        c.setRequestProperty("Referer", "https://www.nseindia.com/")
        c.connectTimeout = 20000; c.readTimeout = 60000
        return if (c.responseCode == 200) c.inputStream.use { it.readBytes() } else null
    }

    /** (trading date, {"SYMBOL|expiry": OI}) for the last session before today. */
    fun prevFuturesOi(): Pair<LocalDate?, Map<String, Long>> {
        var d = todayIst()
        repeat(9) {
            d = d.minusDays(1)
            if (d.dayOfWeek.value >= 6) return@repeat
            val bytes = runCatching { get(BHAV.format(d.format(DateTimeFormatter.BASIC_ISO_DATE))) }.getOrNull()
            if (bytes == null || bytes.size < 2 || bytes[0] != 'P'.code.toByte()) return@repeat
            val out = HashMap<String, Long>()
            ZipInputStream(bytes.inputStream()).use { z ->
                z.nextEntry ?: return@repeat
                val lines = z.bufferedReader().readLines()
                val h = lines.first().split(",")
                val iT = h.indexOf("FinInstrmTp"); val iS = h.indexOf("TckrSymb")
                val iE = h.indexOf("XpryDt"); val iO = h.indexOf("OpnIntrst")
                for (line in lines.drop(1)) {
                    val c = line.split(",")
                    if (c.size > maxOf(iT, iS, iE, iO) && c[iT] == "STF")
                        out["${c[iS]}|${c[iE]}"] = c[iO].toDoubleOrNull()?.toLong() ?: 0L
                }
            }
            return d to out
        }
        return null to emptyMap()
    }

    fun banList(): Set<String> {
        val text = get(BAN)?.toString(Charsets.UTF_8) ?: return emptySet()
        return text.lines().drop(1).mapNotNull { l -> l.split(",").getOrNull(1)?.trim()?.takeIf { it.isNotEmpty() } }.toSet()
    }
}
