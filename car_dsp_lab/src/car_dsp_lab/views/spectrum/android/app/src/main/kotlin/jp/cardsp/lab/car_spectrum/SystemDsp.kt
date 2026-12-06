package jp.cardsp.lab.car_spectrum

import android.media.audiofx.AudioEffect
import android.os.SystemClock
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** A registered authored OS effect, not Android's built-in reverb approximation. */
class SystemDsp(context: android.content.Context? = null) : AutoCloseable {
    private val audio = context?.getSystemService(android.media.AudioManager::class.java)
    private val native = NativeSystemDsp()
    private var handle = 0L
    private var last: ByteArray? = null
    private var retryAt = 0L
    private var failure: String? = null
    private var observedFrames = 0L
    private var lastAdvance = 0L
    private var openedAt = 0L
    private var configCrc = 0L
    private var sourceRevision = 0L
    private var appliedSourceRevision = -1L
    fun sourceChanged() { sourceRevision++ }
    val installed = android.os.Build.VERSION.SDK_INT >= 28 && try { AudioEffect.queryEffects()?.any { it.uuid.toString() == NativeSystemDsp.UUID } == true } catch (_: RuntimeException) { false }
    var requested = true; private set
    fun synchronize(on: Boolean, config: DspConfig) {
        requested = on
        if (!on || !installed) { close(); return }
        if (SystemClock.elapsedRealtime() < retryAt) return
        try {
            if (handle == 0L) { handle = native.create(NativeSystemDsp.UUID); check(handle != 0L); last = null; appliedSourceRevision = -1; openedAt = SystemClock.elapsedRealtime() }
            val value = DspParameters.encode(config)
            if (last?.contentEquals(value) != true) { check(native.configure(handle, value)); last = value; configCrc = java.util.zip.CRC32().also { it.update(value) }.value }
            if (appliedSourceRevision != sourceRevision) {
                check(native.source(handle, sourceRevision)); appliedSourceRevision=sourceRevision
            }
            if (native.isEnabled(handle) != 1) check(native.enable(handle, true))
            failure = null
        } catch (_: RuntimeException) {
            close(); retryAt = SystemClock.elapsedRealtime() + 2000
            failure = "共通DSPに接続できません。システムモジュールと出力経路を確認してください"
        }
    }
    fun connected() = handle != 0L && native.isEnabled(handle) == 1
    fun suspend(message: String) { close(); failure = message; retryAt = SystemClock.elapsedRealtime() + 2000 }
    fun snapshot(): Map<String, Any?> {
        val bytes = if (connected()) native.stats(handle) else null
        val stats = mutableMapOf<String, Any?>()
        var lastProcessNs = 0L
        var timestampAvailable = false
        if (bytes != null && bytes.size in listOf(184,192,208)) {
            val buffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
            val version = buffer.int
            if (version in 1..3) {
                stats["rate"] = buffer.int; stats["frames"] = buffer.long; stats["peak"] = buffer.double
                stats["input_lufs"] = buffer.double.takeIf { it.isFinite() }; stats["normalization_gain_db"] = buffer.double
                stats["levels"] = List(18) { buffer.double }
                if (version >= 2 && bytes.size >= 192) { lastProcessNs = buffer.long; timestampAvailable = true }
                if (version == 3 && bytes.size == 208) { stats["limiter_gain_db"]=buffer.double; stats["source_revision"]=buffer.long }
            }
        }
        val now = SystemClock.elapsedRealtime()
        val frames = stats["frames"] as? Long ?: 0L
        if (frames > observedFrames) lastAdvance = now
        observedFrames = frames
        val age = if (lastProcessNs > 0) ((SystemClock.elapsedRealtimeNanos() - lastProcessNs) / 1000000).coerceAtLeast(0) else null
        val processing = if (timestampAvailable) age != null && age < 2000 else lastAdvance != 0L && now - lastAdvance < 2000
        val routeMissing = audio?.isMusicActive == true && !processing && now - openedAt > 2500
        return stats + mapOf("installed" to installed, "enabled" to requested, "connected" to connected(),
            "processing" to processing, "route_unconfirmed" to routeMissing,
            "process_age_ms" to age, "process_timestamp_available" to timestampAvailable,
            "config_crc" to configCrc.toString(16),
            "scope" to "system_output_mix", "kernel" to "car_dsp_pcm_v1", "message" to (failure ?: when {
                !installed -> "共通DSPのシステムモジュールが未導入です"
                !requested -> "共通DSP OFF"
                connected() && routeMissing -> "再生中の出力経路で共通DSPを確認できません"
                connected() && processing -> "端末の音楽出力に共通DSPを適用中"
                connected() -> "共通DSP待機中（再生待ち）"
                else -> "共通DSP接続待ち"
            }))
    }
    override fun close() { if (handle != 0L) { native.enable(handle, false); native.destroy(handle) }; handle = 0; last = null; observedFrames = 0; lastAdvance = 0 }
}
