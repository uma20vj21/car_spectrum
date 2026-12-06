package jp.cardsp.lab.car_spectrum

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Assume.assumeFalse
import org.junit.Test
import org.junit.runner.RunWith
import kotlin.math.PI
import kotlin.math.sin

@RunWith(AndroidJUnit4::class)
class OutputDspTest {
    private fun track() = AudioTrack.Builder()
        .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).build())
        .setAudioFormat(AudioFormat.Builder().setSampleRate(48000).setChannelMask(AudioFormat.CHANNEL_OUT_STEREO)
            .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build()).setBufferSizeInBytes(19200).build()

    @Test fun ownedSessionAppliesEqAndDifferentRoomDecayThenReleases() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val model = LabState(context)
        val track = track()
        val fx = OutputDsp(track.audioSessionId)
        try {
            val hall = model.presets().first { it.getString("name") == "Concert Hall" }
            val church = model.presets().first { it.getString("name") == "Church" }
            model.update(org.json.JSONObject().put("eq_mode", "Rock"))
            fx.synchronize(true, true, model.settings, hall, true, false)
            assertTrue("Session DSP: ${fx.status()}", fx.connected())
            assertTrue(fx.fieldActive())
            assertTrue(fx.gainAt(0) > 0)
            val firstDecay = fx.decayMs()
            fx.synchronize(true, true, model.settings, church, true, false)
            assertTrue(fx.decayMs() > firstDecay)
            fx.synchronize(false, true, model.settings, church, true, false)
            assertFalse(fx.connected())
        } finally { fx.close(); track.release() }
    }

    @Test fun outputMixConnectsAndOwnedReverbProducesMeasuredTailWithRealSpectrum() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val context = instrumentation.targetContext
        check(context.packageName.endsWith(".fixture")) // Never grant permissions to the user's app.
        val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        assumeFalse("Do not change another playing source during the synthetic test", audio.isMusicActive)
        instrumentation.uiAutomation.grantRuntimePermission(context.packageName, Manifest.permission.RECORD_AUDIO)
        val activity = instrumentation.startActivitySync(Intent(context, EffectsTestActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) as Activity
        val model = LabState(context)
        model.update(org.json.JSONObject().put("eq_mode", "Flat"))
        val preset = model.presets().first { it.getString("name") == "Church" }
        val track = track()
        val capture = ExternalSpectrum(context)
        val fx = OutputDsp()
        val owned = OutputDsp(track.audioSessionId)
        val tone = ShortArray(96000) { (sin(2 * PI * 1000 * (it / 2) / 48000) * 8000).toInt().toShort() }
        val silence = ShortArray(38400)
        fun burstAndTail(): Double {
            track.write(tone, 0, tone.size, AudioTrack.WRITE_BLOCKING)
            println("LIVE FFT: ${capture.status()} levels=${capture.levels}")
            assertTrue("A real tone must be visible in the output FFT", capture.levels.sum() > 0)
            track.write(silence, 0, silence.size, AudioTrack.WRITE_BLOCKING)
            return capture.levels.sum()
        }
        try {
            track.play()
            capture.synchronize(true, true)
            assertTrue(capture.status()["connected"] == true)
            val dry = burstAndTail()
            fx.synchronize(true, true, model.settings, preset, true, false)
            assertTrue("Output DSP: ${fx.status()}", fx.connected())
            assertTrue(fx.fieldActive())
            instrumentation.uiAutomation.executeShellCommand("dumpsys media.audio_flinger").use { descriptor ->
                val dump = java.io.FileInputStream(descriptor.fileDescriptor).bufferedReader().readText()
                val lines = dump.lines()
                lines.forEachIndexed { i, line ->
                    if (line.contains("Environmental Reverb") || line.contains("Dynamics Processing"))
                        println("OUTPUT CHAIN: " + lines.subList((i - 3).coerceAtLeast(0), (i + 8).coerceAtMost(lines.size)).joinToString(" | "))
                }
            }
            fx.close()
            // AOSP's Visualizer is INSERT_FIRST: session-0 FFT is before global FX.
            // An owned-session reverb is before the mixer, so its tail is measurable.
            owned.synchronize(true, true, model.settings, preset, true, false)
            assertTrue(owned.connected())
            val wet = burstAndTail()
            println("MEASURED TAIL: dry=$dry wet=$wet fft=${capture.levels}")
            assertTrue("Real output reverb tail must exceed dry: $dry / $wet", wet > dry + .05)
            for (i in 0..8) assertEquals(capture.levels[2 * i], capture.levels[2 * i + 1], 0.0)
            capture.synchronize(false, true)
            assertTrue(capture.levels.all { it == 0.0 })
        } finally {
            capture.close(); fx.close(); owned.close(); track.release()
            instrumentation.runOnMainSync { activity.finish() }
        }
    }
}
