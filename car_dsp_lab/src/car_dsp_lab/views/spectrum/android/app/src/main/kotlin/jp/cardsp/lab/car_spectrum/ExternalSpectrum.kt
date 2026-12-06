package jp.cardsp.lab.car_spectrum

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.media.audiofx.Visualizer
import android.os.SystemClock
import androidx.core.content.ContextCompat

/** Low-resolution output FFT only: no microphone, PCM re-play or audio file.
 * Session 0 here is the SDK's documented output visualizer, never an insert DSP. */
class ExternalSpectrum(private val context: Context) {
    @Volatile private var capture: Visualizer? = null
    private var requested = false
    private var visible = false
    private var problem: String? = null
    private var failed = false
    private var activeSession = -1
    @Volatile var levels: List<Double> = List(18) { 0.0 }; private set
    @Volatile private var lastData = 0L
    fun permitted() = ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
    fun synchronize(enabled: Boolean, foreground: Boolean, session: Int = 0) {
        if (requested != enabled) failed = false
        requested = enabled; visible = foreground
        if (!enabled || !foreground || !permitted()) { release(); return }
        if (capture != null && activeSession == session) return
        if (failed) return
        release()
        try {
            val fx = Visualizer(session)
            capture = fx; activeSession = session
            val sizes = Visualizer.getCaptureSizeRange()
            fx.captureSize = 1024.coerceIn(sizes[0], sizes[1])
            fx.scalingMode = Visualizer.SCALING_MODE_AS_PLAYED
            check(fx.setDataCaptureListener(object : Visualizer.OnDataCaptureListener {
                override fun onWaveFormDataCapture(v: Visualizer, wave: ByteArray, rate: Int) { }
                override fun onFftDataCapture(v: Visualizer, fft: ByteArray, rate: Int) {
                    if (capture !== v) return
                    levels = FftBands.levels(fft, rate / 1000)
                    lastData = SystemClock.elapsedRealtime()
                }
            }, minOf(20000, Visualizer.getMaxCaptureRate()), false, true) == Visualizer.SUCCESS)
            fx.enabled = true
            problem = null
        } catch (_: RuntimeException) {
            release(); failed = true; problem = "この端末の出力スペアナに接続できません"
        }
    }
    fun status() = mapOf("enabled" to requested, "permission" to permitted(),
        "connected" to (capture != null), "session" to activeSession,
        "receiving" to (lastData > 0 && SystemClock.elapsedRealtime() - lastData < 1500),
        "message" to (problem ?: when {
            !requested -> "外部スペアナ OFF"
            !permitted() -> "表示用の音声取得に録音権限が必要です（マイクは使用しません）"
            !visible -> "画面を開いている間だけ解析します"
            capture == null -> "接続待ち"
            levels.all { it == 0.0 } -> "接続中：無音または解析できない音声"
            else -> "端末出力のスペアナ：解析中"
        }))
    private fun release() {
        val previous = capture
        capture = null
        try { previous?.enabled = false; previous?.release() } catch (_: RuntimeException) { }
        activeSession = -1; levels = List(18) { 0.0 }; lastData = 0
    }
    fun close() { release() }
}
