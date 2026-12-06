package jp.cardsp.lab.car_spectrum

import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Test
import org.junit.runner.RunWith
import kotlin.math.*

/** Owned static PCM bypasses the network, decoder, Flutter and app DSP. */
@RunWith(AndroidJUnit4::class)
class AudioStabilityProbe {
    @Test fun steadyOwnedTone() {
        val ins = InstrumentationRegistry.getInstrumentation()
        val context = ins.targetContext
        check(context.packageName.endsWith(".fixture"))
        check(!(context.getSystemService(Context.AUDIO_SERVICE) as AudioManager).isMusicActive)
        val activity = ins.startActivitySync(Intent(context, EffectsTestActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        val pcm = ShortArray(96000) { (sin(2 * PI * 1000 * (it / 2) / 48000) * 6553).toInt().toShort() }
        val track = AudioTrack.Builder().setAudioAttributes(AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_MEDIA).build()).setAudioFormat(AudioFormat.Builder()
            .setSampleRate(48000).setChannelMask(AudioFormat.CHANNEL_OUT_STEREO)
            .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
            .setTransferMode(AudioTrack.MODE_STATIC).setBufferSizeInBytes(pcm.size * 2).build()
        try {
            check(track.write(pcm, 0, pcm.size) == pcm.size)
            check(track.setLoopPoints(0, 48000, -1) == AudioTrack.SUCCESS)
            track.play()
            SystemClock.sleep(1000)
            println("AUDIO_STABILITY_READY")
            val seconds = InstrumentationRegistry.getArguments().getString("probe_seconds", "10").toLong().coerceIn(10, 30)
            SystemClock.sleep((seconds + 6) * 1000)
            println("AUDIO_STABILITY_RESULT " + JSONObject().put("frames", track.playbackHeadPosition)
                .put("underruns", track.underrunCount).put("rate", track.sampleRate))
            val kernel = DspKernel(48000)
            kernel.configure(DspConfig(enabled = true, gains = DoubleArray(9) { 6.0 },
                early = 4.0, late = 3.0, taps = doubleArrayOf(51.0, 97.0, 159.0, 243.0),
                decay = 4.15, pre = 72.0, echo = .52, echoMs = 333.0, feedback = .32, compression = 3))
            repeat(48000) { kernel.process(.02, .01) } // Warm up JIT before timing.
            val start = SystemClock.elapsedRealtimeNanos()
            repeat(96000) { kernel.process(.02, .01) }
            println("AUDIO_STABILITY_KERNEL " + JSONObject().put("audio_ms", 2000)
                .put("processing_ms", (SystemClock.elapsedRealtimeNanos() - start) / 1e6))
        } finally {
            if (track.state == AudioTrack.STATE_INITIALIZED) track.stop()
            track.release()
            ins.runOnMainSync { activity.finish() }
        }
    }
}
