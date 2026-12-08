package com.saket.stockmarket

import org.junit.Assert.assertEquals
import org.junit.Test
import kotlin.math.sin

/** Reference values come from the Mac app's Python functions (live/indicators.py, live/charts.py). */
class LogicTest {
    private val c = DoubleArray(120) { 100 + 10 * sin(it / 6.0) + it * 0.05 }
    private val t0 = java.time.Instant.parse("2026-12-01T03:45:00Z").epochSecond

    @Test fun totpMatchesRfc6238() {
        // RFC 6238 SHA-1 test vector: secret "12345678901234567890", T = 59 s -> 94287082 (last 6 digits)
        assertEquals("287082", Totp.code("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", 59_000))
        assertEquals("081804", Totp.code("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", 1_111_111_109_000))
    }

    @Test fun macdAndRsiMatchPython() {
        val m = Ind.macd(c.copyOf(80))
        assertEquals(1.4589086582393662, m.macd.last(), 1e-9)
        assertEquals(-0.3055191800748458, m.signal.last(), 1e-9)
        assertEquals(75.74865873474627, Ind.rsi(c.copyOf(80))!!, 1e-9)
    }

    @Test fun zeroCrossTodayMatchesPython() {
        val expect = mapOf(40 to ("BEAR" to 16), 47 to ("BULL" to 3), 54 to ("BULL" to 10), 61 to (null to null),
            68 to ("BEAR" to 4), 75 to ("BEAR" to 11), 82 to ("BULL" to 1), 89 to ("BULL" to 8), 96 to ("BULL" to 15),
            103 to ("BEAR" to 2), 110 to ("BEAR" to 9), 117 to (null to null))
        for ((n, e) in expect) {
            val x = c.copyOf(n)
            val r = Ind.zeroCrossToday(Ind.macd(x), LongArray(n) { t0 + it * 900L }, 3)
            assertEquals("n=$n side", e.first, r.side)
            assertEquals("n=$n ago", e.second, r.ago)
        }
    }

    @Test fun bucketsFollowNseSession() {
        val t = java.time.ZonedDateTime.of(2026, 12, 8, 10, 7, 30, 0, IST).toEpochSecond()
        val b = bucketStart(t)
        assertEquals(java.time.ZonedDateTime.of(2026, 12, 8, 10, 0, 0, 0, IST).toEpochSecond(), b)
        assertEquals(true, sessionOpen(t))
        assertEquals(false, sessionOpen(java.time.ZonedDateTime.of(2026, 12, 12, 10, 0, 0, 0, IST).toEpochSecond())) // Saturday
    }
}
