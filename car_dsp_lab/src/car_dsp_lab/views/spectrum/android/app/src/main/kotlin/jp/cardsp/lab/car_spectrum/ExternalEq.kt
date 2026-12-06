package jp.cardsp.lab.car_spectrum

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.media.audiofx.AudioEffect
import android.media.audiofx.DynamicsProcessing
import android.media.audiofx.Equalizer
import android.os.Build
import androidx.core.content.ContextCompat
import kotlin.math.ln

/** Session-scoped OS effects. Never capture audio or attach to global session 0.
 * Players must announce OPEN/CLOSE_AUDIO_EFFECT_CONTROL_SESSION. */
class ExternalEq(
    private val context: Context,
    private val changed: () -> Unit,
    private val packages: Map<String, String> = MusicRemote.TARGETS
) {
    private val sessions = mutableMapOf<String, Int>()
    private var selected: String? = null
    private var permitted = false
    private var session = 0
    private var sessionPackage: String? = null
    private var effect: AudioEffect? = null
    private var gains = DoubleArray(9)
    private var engine = ""
    private var bands = 0
    private var problem: String? = null
    private var failedSession = 0
    var enabled = false; private set
    private var registered = false
    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            val pkg = intent.getStringExtra(AudioEffect.EXTRA_PACKAGE_NAME) ?: return
            if (pkg !in packages.values) return
            if (Build.VERSION.SDK_INT >= 34 && sentFromUid >= 0) {
                val uid = try { context.packageManager.getApplicationInfo(pkg, 0).uid } catch (_: Exception) { return }
                if (uid != sentFromUid) return
            }
            announce(pkg, intent.getIntExtra(AudioEffect.EXTRA_AUDIO_SESSION, 0),
                intent.action == AudioEffect.ACTION_OPEN_AUDIO_EFFECT_CONTROL_SESSION)
        }
    }
    fun start() {
        if (registered) return
        val filter = IntentFilter(AudioEffect.ACTION_OPEN_AUDIO_EFFECT_CONTROL_SESSION)
        filter.addAction(AudioEffect.ACTION_CLOSE_AUDIO_EFFECT_CONTROL_SESSION)
        ContextCompat.registerReceiver(context, receiver, filter, ContextCompat.RECEIVER_EXPORTED)
        registered = true
    }
    fun announce(pkg: String, id: Int, open: Boolean) {
        if (pkg !in packages.values || id <= 0) return
        if (open) { sessions[pkg] = id; failedSession = 0 } else if (sessions[pkg] == id) sessions.remove(pkg)
        synchronize(selected, permitted)
        changed()
    }
    fun setEnabled(value: Boolean) {
        if (enabled == value) return
        enabled = value
        failedSession = 0
        problem = null
        synchronize(selected, permitted)
    }
    fun configure(value: DoubleArray) {
        require(value.size == 9 && value.all { it.isFinite() && it in -9.0..9.0 })
        if (gains.contentEquals(value)) return
        gains = value.copyOf()
        apply()
    }
    fun synchronize(provider: String?, accessAndSession: Boolean) {
        if (selected != provider) { release(); failedSession = 0; problem = null }
        selected = provider
        permitted = accessAndSession
        val id = if (enabled && permitted) sessions[packages[provider]] ?: 0 else 0
        if (id > 0 && failedSession == id) return
        if (session == id && (id == 0 || effect != null)) return
        release()
        if (id <= 0) return
        session = id
        sessionPackage = packages[provider]
        try {
            if (Build.VERSION.SDK_INT >= 28) {
                try {
                    val config = DynamicsProcessing.Config.Builder(
                        DynamicsProcessing.VARIANT_FAVOR_FREQUENCY_RESOLUTION, 2,
                        true, 9, false, 0, false, 0, true).build()
                    effect = DynamicsProcessing(0, id, config)
                    engine = "Android 9-band EQ"; bands = 9
                } catch (_: RuntimeException) { effect = null }
            }
            if (effect == null) {
                effect = Equalizer(0, id)
                engine = "Android EQ"; bands = (effect as Equalizer).numberOfBands.toInt()
            }
            effect!!.setControlStatusListener { source, control ->
                if (effect === source) { if (control) apply(); changed() }
            }
            apply()
        } catch (_: RuntimeException) {
            release(); failedSession = id; problem = "この端末では音声セッションへのEQ接続を利用できません"
        }
    }
    private fun apply() {
        val fx = effect ?: return
        try {
            if (!fx.hasControl()) return
            if (Build.VERSION.SDK_INT >= 28 && fx is DynamicsProcessing) {
                fx.setPreEqAllChannelsTo(DynamicsProcessing.Eq(true, true, 9))
                val cutoffs = floatArrayOf(85f, 173f, 354f, 707f, 1414f, 2828f, 5657f, 11314f, 20000f)
                for (i in gains.indices) fx.setPreEqBandAllChannelsTo(i,
                    DynamicsProcessing.EqBand(true, cutoffs[i], gains[i].toFloat()))
                fx.setLimiterAllChannelsTo(DynamicsProcessing.Limiter(true, true, 0, 1f, 100f, 20f, -1f, 0f))
            } else if (fx is Equalizer) {
                // Device EQs often expose five bands. Interpolate in log frequency.
                val range = fx.bandLevelRange
                for (i in 0 until fx.numberOfBands.toInt()) {
                    val gain = interpolate(fx.getCenterFreq(i.toShort()) / 1000.0)
                    fx.setBandLevel(i.toShort(), (gain * 100).toInt().coerceIn(range[0].toInt(), range[1].toInt()).toShort())
                }
            }
            check(fx.setEnabled(true) == AudioEffect.SUCCESS)
            problem = null
        } catch (_: RuntimeException) { failedSession = session; release(); problem = "EQの接続が切れました。再生し直してください" }
    }
    private fun interpolate(frequency: Double): Double {
        val frequencies = doubleArrayOf(60.0, 120.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0, 16000.0)
        if (frequency <= frequencies[0]) return gains[0]
        for (i in 1 until frequencies.size) if (frequency <= frequencies[i]) {
            val t = ln(frequency / frequencies[i - 1]) / ln(frequencies[i] / frequencies[i - 1])
            return gains[i - 1] + t * (gains[i] - gains[i - 1])
        }
        return gains.last()
    }
    fun connected(): Boolean = try { effect?.hasControl() == true && effect?.enabled == true } catch (_: RuntimeException) { false }
    /** Read the attached engine, so device tests verify OS configuration rather
     * than just the requested settings. No audio data is read. */
    internal fun appliedGains(): List<Float> {
        val fx = effect
        return if (Build.VERSION.SDK_INT >= 28 && fx is DynamicsProcessing)
            gains.indices.map { fx.getPreEqBandByChannelIndex(0, it).gain }
        else emptyList()
    }
    internal fun stagesEnabled(): Boolean {
        val fx = effect
        return Build.VERSION.SDK_INT >= 28 && fx is DynamicsProcessing &&
            fx.getPreEqByChannelIndex(0).isEnabled && fx.getPreEqByChannelIndex(1).isEnabled &&
            fx.getLimiterByChannelIndex(0).isEnabled && fx.getLimiterByChannelIndex(1).isEnabled
    }
    fun status(): Map<String, Any?> = mapOf("enabled" to enabled, "connected" to connected(),
        "engine" to engine, "bands" to bands, "session" to session,
        "package" to sessionPackage,
        "message" to (problem ?: when {
            !enabled -> "外部EQ OFF"
            !permitted -> "通知へのアクセスを許可し、公式アプリで再生してください"
            session == 0 -> "セッション通知を待機中。再生し直しても待機のままなら未対応です"
            !connected() -> "他の音質設定が優先されています"
            else -> "$engine 接続中（実機のEQとは周波数特性が異なります）"
        }))
    private fun release() {
        try { effect?.setControlStatusListener(null); effect?.release() } catch (_: RuntimeException) { }
        effect = null; session = 0; sessionPackage = null; engine = ""; bands = 0
    }
    fun close() { release(); if (registered) context.unregisterReceiver(receiver); registered = false }
}
