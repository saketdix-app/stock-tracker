package com.saket.stockmarket

import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.nio.ByteBuffer
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/** RFC 6238 TOTP (SHA-1, 6 digits, 30 s), the same codes as Google Authenticator. */
object Totp {
    private fun base32(s: String): ByteArray {
        val alpha = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
        val clean = s.uppercase().replace(" ", "").trimEnd('=')
        var buf = 0; var bits = 0
        val out = ArrayList<Byte>()
        for (ch in clean) {
            val v = alpha.indexOf(ch)
            require(v >= 0) { "TOTP secret is not base32 (letters A-Z and digits 2-7)" }
            buf = (buf shl 5) or v; bits += 5
            if (bits >= 8) { out.add(((buf shr (bits - 8)) and 0xff).toByte()); bits -= 8 }
        }
        return out.toByteArray()
    }

    fun code(secret: String, timeMs: Long = System.currentTimeMillis()): String {
        val mac = Mac.getInstance("HmacSHA1")
        mac.init(SecretKeySpec(base32(secret), "HmacSHA1"))
        val h = mac.doFinal(ByteBuffer.allocate(8).putLong(timeMs / 30000).array())
        val o = h[h.size - 1].toInt() and 0xf
        val bin = ((h[o].toInt() and 0x7f) shl 24) or ((h[o + 1].toInt() and 0xff) shl 16) or
                ((h[o + 2].toInt() and 0xff) shl 8) or (h[o + 3].toInt() and 0xff)
        return "%06d".format(bin % 1_000_000)
    }
}

class ApiError(msg: String) : IOException(msg)

/**
 * Angel One SmartAPI over plain HTTPS (the same endpoints the Python SDK uses). Read-only market data:
 * this app never calls any order endpoint.
 */
class Angel(private val creds: Creds) {
    private var jwt: String? = null
    private var histGap = 1100L        // ms between history calls; widens if Angel rate-limits
    private var lastHist = 0L
    private var lastQuote = 0L

    val loggedIn get() = jwt != null

    private fun post(path: String, body: JSONObject, auth: Boolean = true): JSONObject {
        val c = URL(ROOT + path).openConnection() as HttpURLConnection
        c.requestMethod = "POST"
        c.connectTimeout = 15000; c.readTimeout = 30000
        c.doOutput = true
        for ((k, v) in mapOf("Content-Type" to "application/json", "Accept" to "application/json",
            "X-UserType" to "USER", "X-SourceID" to "WEB", "X-ClientLocalIP" to "127.0.0.1",
            "X-ClientPublicIP" to "127.0.0.1", "X-MACAddress" to "00:00:00:00:00:00",
            "X-PrivateKey" to creds.apiKey)) c.setRequestProperty(k, v)
        if (auth) c.setRequestProperty("Authorization", "Bearer $jwt")
        c.outputStream.use { it.write(body.toString().toByteArray()) }
        val code = c.responseCode
        val text = (if (code in 200..299) c.inputStream else c.errorStream)?.bufferedReader()?.use { it.readText() } ?: ""
        if (text.isBlank() || !text.trimStart().startsWith("{")) throw ApiError("HTTP $code ${text.take(120)}")
        return JSONObject(text)
    }

    private fun data(r: JSONObject): Any? {
        if (!r.optBoolean("status", false)) throw ApiError(r.optString("message").ifBlank { r.toString().take(160) })
        return r.opt("data")
    }

    fun login() {
        val r = post(LOGIN, JSONObject().put("clientcode", creds.client).put("password", creds.mpin)
            .put("totp", Totp.code(creds.totp)), auth = false)
        val d = data(r) as? JSONObject ?: throw ApiError("Angel login: no data")
        jwt = d.getString("jwtToken")
    }

    /** FULL quotes, 50 tokens per request (Angel's limit), about 1 request per second. */
    fun quotes(exchange: String, tokens: List<String>): List<JSONObject> {
        val out = ArrayList<JSONObject>()
        for (chunk in tokens.chunked(50)) {
            pace(true)
            val r = post(QUOTE, JSONObject().put("mode", "FULL")
                .put("exchangeTokens", JSONObject().put(exchange, JSONArray(chunk))))
            val d = data(r) as? JSONObject ?: continue
            val f = d.optJSONArray("fetched") ?: continue
            for (i in 0 until f.length()) out.add(f.getJSONObject(i))
        }
        return out
    }

    /** Candles [time, o, h, l, c, v]; interval FIFTEEN_MINUTE or ONE_DAY. Retries and slows down on rate limits. */
    fun candles(exchange: String, token: String, interval: String, days: Long): JSONArray {
        val now = LocalDateTime.now(IST)
        val body = JSONObject().put("exchange", exchange).put("symboltoken", token).put("interval", interval)
            .put("fromdate", now.minusDays(days).format(FMT)).put("todate", now.format(FMT))
        return history(CANDLE, body)
    }

    /** Open interest history (fallback for previous-day OI when NSE's bhavcopy is unavailable). */
    fun oiData(token: String, days: Long): JSONArray {
        val now = LocalDateTime.now(IST)
        val body = JSONObject().put("exchange", "NFO").put("symboltoken", token).put("interval", "ONE_DAY")
            .put("fromdate", now.minusDays(days).format(FMT)).put("todate", now.format(FMT))
        return history(OI, body)
    }

    private fun history(path: String, body: JSONObject): JSONArray {
        var err = ""
        repeat(4) {
            pace(false)
            try {
                val d = data(post(path, body))
                histGap = maxOf(1100L, histGap - 100)
                return d as? JSONArray ?: JSONArray()
            } catch (e: IOException) {
                err = e.message ?: "error"
                val m = err.lowercase()
                if ("rate" in m || "access denied" in m || "429" in m) histGap = minOf(6000L, histGap * 2)
                else if ("token" in m && "invalid" in m) throw e
            }
        }
        throw ApiError(err)
    }

    private fun pace(quote: Boolean) {
        val gap = if (quote) 1050L else histGap
        val last = if (quote) lastQuote else lastHist
        val wait = last + gap - System.currentTimeMillis()
        if (wait > 0) Thread.sleep(wait)
        if (quote) lastQuote = System.currentTimeMillis() else lastHist = System.currentTimeMillis()
    }

    companion object {
        const val ROOT = "https://apiconnect.angelone.in"
        const val LOGIN = "/rest/auth/angelbroking/user/v1/loginByPassword"
        const val QUOTE = "/rest/secure/angelbroking/market/v1/quote"
        const val CANDLE = "/rest/secure/angelbroking/historical/v1/getCandleData"
        const val OI = "/rest/secure/angelbroking/historical/v1/getOIData"
        val FMT: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm")
    }
}
