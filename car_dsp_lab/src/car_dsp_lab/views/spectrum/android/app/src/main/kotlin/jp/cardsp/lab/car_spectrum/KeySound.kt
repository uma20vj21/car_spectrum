package jp.cardsp.lab.car_spectrum

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import android.os.Build
import android.os.SystemClock

/** A short UI sound on its own track. No audio-focus request or music-player operation.
 * Prefer the actual LOW_LATENCY (FAST) mode to avoid software output-mix effects.
 * On other outputs the user accepts an affected beep; music DSP stays enabled. */
class KeySound : AutoCloseable {
    private var track: AudioTrack? = null
    private var lastPlay = -1000L
    private var problem: String? = null
    private var plays = 0
    private var fast = false
    private var affected = false
    private var level = "Mid"

    fun play(enabled: Boolean, outputDsp: Boolean, volumeLevel: String = "Mid"): Boolean {
        if (!enabled) return false
        val now = SystemClock.elapsedRealtime()
        if (now - lastPlay < 70) return false
        return try {
            val rate = AudioTrack.getNativeOutputSampleRate(AudioManager.STREAM_SYSTEM)
            if (track?.sampleRate != rate) close()
            if (track == null) {
                val pcm = KeyTone.pcm(rate, "High")
                val builder = AudioTrack.Builder().setAudioAttributes(AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_ASSISTANCE_SONIFICATION)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
                    .setAudioFormat(AudioFormat.Builder().setSampleRate(rate)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
                    .setTransferMode(AudioTrack.MODE_STATIC).setBufferSizeInBytes(pcm.size * 2)
                if (Build.VERSION.SDK_INT >= 26) builder.setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY)
                val created = builder.build()
                track = created
                check(created.write(pcm, 0, pcm.size) == pcm.size)
            }
            val tone = track!!
            fast = Build.VERSION.SDK_INT >= 26 && tone.performanceMode == AudioTrack.PERFORMANCE_MODE_LOW_LATENCY
            affected = outputDsp && !fast
            tone.stop()
            check(tone.reloadStaticData() == AudioTrack.SUCCESS)
            check(tone.setVolume((KeyTone.gain(volumeLevel) / 2).toFloat()) == AudioTrack.SUCCESS)
            level = volumeLevel
            tone.play()
            lastPlay = SystemClock.elapsedRealtime(); plays++; problem = null
            true
        } catch (_: RuntimeException) {
            close()
            problem = "操作音を再生できません。出力機器を確認してください。"
            false // A missing output must never cancel the user's button action.
        }
    }
    fun status() = mapOf("available" to (track != null && problem == null),
        "low_latency" to fast, "plays" to plays, "volume_level" to level, "message" to (problem ?:
            if (affected) "この出力では外部DSPの効果が操作音にも加わります。" else null))
    internal fun sessionId() = track?.audioSessionId ?: -1
    internal fun framesPlayed() = track?.playbackHeadPosition ?: 0
    override fun close() {
        try { track?.stop(); track?.release() } catch (_: RuntimeException) { }
        track = null; fast = false; affected = false; problem = null
    }
}
