package jp.cardsp.lab.car_spectrum

import android.media.audiofx.AudioEffect
import android.media.audiofx.DynamicsProcessing
import android.media.audiofx.EnvironmentalReverb
import android.os.Build
import org.json.JSONObject
import kotlin.math.*

/** Opt-in legacy output-mix effects, using public SDK only. Android deprecates
 * global insert effects; capability/control must be checked on every device.
 * Native parameters approximate the receiver fields, not the custom PCM kernel.
 * An isolated fixture tests both an owned session and the idle output mix. */
class OutputDsp(private val session: Int = 0) {
    private var reverb: EnvironmentalReverb? = null
    private var outputReverb: NativeReverb? = null
    private var dynamics: DynamicsProcessing? = null
    private var requested = false
    private var eligible = false
    private var failed = false
    private var field = false
    private var lastConfig = ""
    private var problem: String? = null
    fun synchronize(on: Boolean, canApply: Boolean, s: JSONObject, preset: JSONObject, enabled: Boolean, att: Boolean) {
        requested = on; eligible = canApply
        if (!on || !canApply) { release(); failed = false; problem = null; return }
        if (failed) return
        if (Build.VERSION.SDK_INT < 28) { failed = true; problem = "外部DSPはAndroid 9以降で利用できます"; return }
        try {
            if (dynamics == null) {
                if (session == 0) {
                    outputReverb = NativeReverb().also { it.open() }
                } else {
                    val rev = EnvironmentalReverb(0, session)
                    reverb = rev
                    check(rev.descriptor.connectMode == AudioEffect.EFFECT_INSERT)
                }
                // Create the protecting dynamics stage after the reverb.
                val config = DynamicsProcessing.Config.Builder(
                    DynamicsProcessing.VARIANT_FAVOR_FREQUENCY_RESOLUTION, 2,
                    true, 9, true, 1, false, 0, true).build()
                dynamics = DynamicsProcessing(0, session, config)
                lastConfig = ""
            }
            check((outputReverb != null || reverb?.hasControl() == true) && dynamics!!.hasControl())
            val key = "$s|$preset|$enabled|$att"
            if (key == lastConfig && connected()) return
            configure(s, preset, enabled, att)
            lastConfig = key; problem = null
        } catch (_: RuntimeException) {
            release(); failed = true; problem = "端末出力へのDSP接続を利用できません。音声セッションEQを使用してください"
        }
    }
    private fun configure(s: JSONObject, p: JSONObject, enabled: Boolean, att: Boolean) {
        val dp = dynamics!!
        field = enabled && p.getString("key") != "k_bypass"
        val room = when (s.optString("room")) { "Small" -> .78; "Large" -> 1.23; else -> 1.0 }
        val strength = when (s.optString("nuance")) { "Low" -> .45; "High" -> 1.0; else -> .70 }
        fun mb(value: Double) = if (value <= 0) -9000 else (2000 * log10(value)).roundToInt().coerceIn(-9000, 0)
        val properties = EnvironmentalReverb.Settings().apply {
            roomLevel = (-300).toShort()
            roomHFLevel = (-1800).toShort()
            decayTime = (p.optDouble("decay_s", 1.0) * 1000 * room).roundToInt().coerceIn(100, 20000)
            decayHFRatio = (p.getJSONArray("tail_hz").getDouble(1) / 10).roundToInt().coerceIn(100, 1800).toShort()
            reflectionsLevel = mb(p.optDouble("early", .2) * strength * s.optDouble("early_pct", 100.0) / 100).toShort()
            reflectionsDelay = (p.optDouble("pre_ms", 15.0) * room).roundToInt().coerceIn(0, 300)
            val seat = when (s.optString("position")) { "Front" -> .8; "Rear" -> 1.3; else -> 1.0 }
            val late = p.optDouble("late", .2) * s.optDouble("late_pct", 100.0) / 100 +
                .25 * p.optDouble("echo") * s.optDouble("echo_pct", 100.0) / 100
            // EnvironmentalReverb's late level allows +20 dB. The reference LVM
            // engine subtracts that maximum internally before forming wet gain.
            reverbLevel = (mb(late * strength * seat * s.optDouble("rear_pct", 100.0) / 100) + 2000).coerceIn(-9000, 2000).toShort()
            reverbDelay = (p.optDouble("pre_ms", 15.0) * room).roundToInt().coerceIn(0, 100)
            diffusion = (500 + p.getJSONArray("taps_ms").length() * 40).coerceIn(0, 1000).toShort()
            density = 1000
        }
        if (outputReverb != null) outputReverb!!.configure(properties, field)
        else { reverb!!.properties = properties; check(reverb!!.setEnabled(field) == AudioEffect.SUCCESS) }
        dp.setPreEqAllChannelsTo(DynamicsProcessing.Eq(true, true, 9))
        val cutoffs = floatArrayOf(85f, 173f, 354f, 707f, 1414f, 2828f, 5657f, 11314f, 20000f)
        val bass = doubleArrayOf(1.0, 1.0, .7, .25, 0.0, 0.0, 0.0, 0.0, 0.0)
        val treble = doubleArrayOf(0.0, 0.0, 0.0, 0.0, 0.0, .25, .7, 1.0, 1.0)
        for (i in 0..8) {
            val boost = if (field && i < s.optInt("dbb_step", 2)) 2.0 else 0.0
            val gain = s.getJSONArray("eq_gains").getDouble(i) + boost +
                s.optDouble("bass_db") * bass[i] + s.optDouble("treble_db") * treble[i]
            dp.setPreEqBandAllChannelsTo(i, DynamicsProcessing.EqBand(true, cutoffs[i], gain.coerceIn(-18.0, 18.0).toFloat()))
        }
        val compression = if (enabled) s.optInt("compression").coerceIn(0, 3) else 0
        dp.setMbcAllChannelsTo(DynamicsProcessing.Mbc(true, compression > 0, 1))
        dp.setMbcBandAllChannelsTo(0, DynamicsProcessing.MbcBand(compression > 0, 20000f,
            10f, 180f, floatArrayOf(1f, 1.5f, 2f, 3f)[compression], -24f, 6f, -70f, 1f, 0f,
            floatArrayOf(0f, 3f, 6f, 9f)[compression]))
        dp.setLimiterAllChannelsTo(DynamicsProcessing.Limiter(true, true, 0, 1f, 100f, 20f, -1f, 0f))
        val base = if (att) -20f else 0f
        val position = if (enabled) s.optString("position") else "All"
        dp.setInputGainbyChannel(0, base + if (position == "Front Right") -2f else 0f)
        dp.setInputGainbyChannel(1, base + if (position == "Front Left") -2f else 0f)
        check(dp.setEnabled(true) == AudioEffect.SUCCESS)
    }
    fun connected() = try { dynamics?.hasControl() == true && dynamics?.enabled == true &&
        (outputReverb?.current() == true || reverb?.hasControl() == true) } catch (_: RuntimeException) { false }
    fun fieldActive() = connected() && field
    internal fun decayMs() = reverb?.decayTime ?: 0
    internal fun gainAt(band: Int) = dynamics?.getPreEqBandByChannelIndex(0, band)?.gain ?: 0f
    fun status() = mapOf("enabled" to requested, "connected" to connected(), "field_active" to fieldActive(),
        "scope" to "output_mix", "message" to (problem ?: when {
            !requested -> "外部DSP OFF"
            !eligible -> "通知アクセスを許可し、公式アプリで再生してください"
            !connected() -> "DSP接続待ち"
            else -> "端末出力全体へ適用中（Android音場近似）"
        }))
    private fun release() {
        outputReverb?.close(); outputReverb = null
        try { reverb?.enabled = false; reverb?.release() } catch (_: RuntimeException) { }
        try { dynamics?.enabled = false; dynamics?.release() } catch (_: RuntimeException) { }
        reverb = null; dynamics = null; field = false; lastConfig = ""
    }
    fun close() = release()
}
