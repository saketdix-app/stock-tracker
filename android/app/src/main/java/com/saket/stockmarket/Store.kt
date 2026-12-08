package com.saket.stockmarket

import android.content.Context
import android.content.SharedPreferences
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Broker keys, encrypted on this phone only.
 * Each value is AES-256-GCM encrypted with a key that lives in the Android Keystore (it never leaves the
 * secure hardware and cannot be exported); only the ciphertext is written to app-private storage.
 * The keys are never sent anywhere except to Angel One's own login API.
 */
class SecureStore(ctx: Context) {
    private val prefs = ctx.getSharedPreferences("secure_keys", Context.MODE_PRIVATE)

    private fun key(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getEntry(ALIAS, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return gen.generateKey()
    }

    fun put(name: String, value: String) {
        if (value.isEmpty()) {
            prefs.edit().remove(name).apply(); return
        }
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.ENCRYPT_MODE, key())
        val blob = c.iv + c.doFinal(value.toByteArray(Charsets.UTF_8))
        prefs.edit().putString(name, Base64.encodeToString(blob, Base64.NO_WRAP)).apply()
    }

    fun get(name: String): String {
        val b64 = prefs.getString(name, null) ?: return ""
        return try {
            val blob = Base64.decode(b64, Base64.NO_WRAP)
            val c = Cipher.getInstance("AES/GCM/NoPadding")
            c.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, blob, 0, 12))
            String(c.doFinal(blob, 12, blob.size - 12), Charsets.UTF_8)
        } catch (e: Exception) {
            ""
        }
    }

    fun has(name: String) = prefs.contains(name)
    fun clearAll() = prefs.edit().clear().apply()

    val creds: Creds get() = Creds(get(API_KEY), get(CLIENT), get(MPIN), get(TOTP))

    companion object {
        private const val ALIAS = "stockmarket_keys"
        const val API_KEY = "api_key"
        const val CLIENT = "client_code"
        const val MPIN = "mpin"
        const val TOTP = "totp_secret"
        val FIELDS = listOf(API_KEY to "SmartAPI key", CLIENT to "Client code", MPIN to "MPIN", TOTP to "TOTP secret")
    }
}

data class Creds(val apiKey: String, val client: String, val mpin: String, val totp: String) {
    val missing: List<String>
        get() = listOfNotNull(
            "SmartAPI key".takeIf { apiKey.isBlank() }, "Client code".takeIf { client.isBlank() },
            "MPIN".takeIf { mpin.isBlank() }, "TOTP secret".takeIf { totp.isBlank() })
}

/** Non-secret settings: signal thresholds and alert choices (same defaults as the Mac app). */
class Settings(ctx: Context) {
    val p: SharedPreferences = ctx.getSharedPreferences("settings", Context.MODE_PRIVATE)
    var pricePct get() = p.getFloat("price_pct", 2.0f).toDouble(); set(v) = p.edit().putFloat("price_pct", v.toFloat()).apply()
    var oiPct get() = p.getFloat("oi_pct", 5.0f).toDouble(); set(v) = p.edit().putFloat("oi_pct", v.toFloat()).apply()
    var crossWithin get() = p.getInt("cross_within", 3); set(v) = p.edit().putInt("cross_within", v).apply()
    var rsiLevel get() = p.getFloat("rsi_level", 60f).toDouble(); set(v) = p.edit().putFloat("rsi_level", v.toFloat()).apply()
    var useRsi get() = p.getBoolean("use_rsi", true); set(v) = p.edit().putBoolean("use_rsi", v).apply()
    var useSma get() = p.getBoolean("use_sma", true); set(v) = p.edit().putBoolean("use_sma", v).apply()
    var macdRule get() = p.getString("macd_rule", "today0")!!; set(v) = p.edit().putString("macd_rule", v).apply()
    var notifyReady get() = p.getBoolean("notify_ready", true); set(v) = p.edit().putBoolean("notify_ready", v).apply()
    var notifyExit get() = p.getBoolean("notify_exit", true); set(v) = p.edit().putBoolean("notify_exit", v).apply()
    var shorts get() = p.getBoolean("shorts", true); set(v) = p.edit().putBoolean("shorts", v).apply()
    var autoStart get() = p.getBoolean("auto_start", true); set(v) = p.edit().putBoolean("auto_start", v).apply()
    var pollSecs get() = p.getInt("poll_secs", 15); set(v) = p.edit().putInt("poll_secs", v).apply()
}
