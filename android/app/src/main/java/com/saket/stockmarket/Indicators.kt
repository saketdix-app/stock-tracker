package com.saket.stockmarket

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/** One candle. t = start time, epoch seconds. */
class Bar(val t: Long, var o: Double, var h: Double, var l: Double, var c: Double, var v: Long)

fun clip(x: Double?, lo: Double = -1.0, hi: Double = 1.0): Double =
    if (x == null || x.isNaN()) 0.0 else max(lo, min(hi, x))

/** Same maths as the Mac app (pandas ewm adjust=False). */
object Ind {
    fun ema(x: DoubleArray, span: Int): DoubleArray {
        val a = 2.0 / (span + 1)
        val out = DoubleArray(x.size)
        for (i in x.indices) out[i] = if (i == 0) x[0] else a * x[i] + (1 - a) * out[i - 1]
        return out
    }

    class Macd(val macd: DoubleArray, val signal: DoubleArray) {
        val hist = DoubleArray(macd.size) { macd[it] - signal[it] }
    }

    fun macd(c: DoubleArray): Macd {
        val f = ema(c, 12); val s = ema(c, 26)
        val line = DoubleArray(c.size) { f[it] - s[it] }
        return Macd(line, ema(line, 9))
    }

    /** Wilder RSI(14) of the last close. */
    fun rsi(c: DoubleArray, n: Int = 14): Double? {
        if (c.size < 2) return null
        val a = 1.0 / n
        var up = 0.0; var dn = 0.0
        for (i in 1 until c.size) {
            val d = c[i] - c[i - 1]
            val u = max(d, 0.0); val w = max(-d, 0.0)
            if (i == 1) { up = u; dn = w } else { up = a * u + (1 - a) * up; dn = a * w + (1 - a) * dn }
        }
        return 100 - 100 / (1 + up / (if (dn == 0.0) 1e-12 else dn))
    }

    data class Cross(val side: String?, val index: Int?, val ago: Int?)

    /** Zero cross of col within the last `within` candles (col = MACD line, signal line or histogram). */
    fun lastCross(col: DoubleArray, within: Int): Cross {
        val n = col.size
        var i = n - 1
        while (i > max(n - 1 - within, 0)) {
            if (col[i - 1] <= 0 && 0 < col[i]) return Cross("BULL", i, n - 1 - i)
            if (col[i - 1] >= 0 && 0 > col[i]) return Cross("BEAR", i, n - 1 - i)
            i--
        }
        return Cross(null, null, null)
    }

    /** Rule "today0": MACD or signal line crossed 0 today (or within N candles) and both are still on that side. */
    fun zeroCrossToday(m: Macd, times: LongArray, within: Int): Cross {
        val n = m.macd.size
        if (n < 2) return Cross(null, null, null)
        val day = dayOf(times[n - 1])
        val today = times.count { dayOf(it) == day }
        val look = max(within, today)
        val side = when {
            m.macd[n - 1] > 0 && m.signal[n - 1] > 0 -> "BULL"
            m.macd[n - 1] < 0 && m.signal[n - 1] < 0 -> "BEAR"
            else -> return Cross(null, null, null)
        }
        var i = n - 1
        while (i > max(n - 1 - look, 0)) {
            for (v in arrayOf(m.macd, m.signal)) {
                if ((side == "BULL" && v[i - 1] <= 0 && 0 < v[i]) || (side == "BEAR" && v[i - 1] >= 0 && 0 > v[i]))
                    return Cross(side, i, n - 1 - i)
            }
            i--
        }
        return Cross(null, null, null)
    }

    fun dayOf(t: Long): Long = (t + 19800) / 86400  // IST calendar day

    fun atr(b: List<Bar>, n: Int = 14): Double? {
        if (b.size < n + 1) return null
        var s = 0.0
        for (i in b.size - n until b.size) {
            val p = b[i - 1]; val x = b[i]
            s += maxOf(x.h - x.l, abs(x.h - p.c), abs(x.l - p.c))
        }
        return s / n
    }

    /** Volume of bars[i] vs the same 15m slot on earlier days (median of recent bars as fallback). */
    fun slotRvol(b: List<Bar>, i: Int): Double? {
        val t = b[i].t
        val slot = (t + 19800) % 86400
        val same = (0 until i).map { b[it] }.filter { (it.t + 19800) % 86400 == slot && dayOf(it.t) < dayOf(t) && it.v > 0 }
        if (same.size >= 2) {
            val last = same.takeLast(5)
            return b[i].v / (last.sumOf { it.v }.toDouble() / last.size)
        }
        val prior = (max(0, i - 50) until i).map { b[it].v }.filter { it > 0 }.sorted()
        return if (prior.size >= 10) b[i].v.toDouble() / prior[prior.size / 2] else null
    }
}
