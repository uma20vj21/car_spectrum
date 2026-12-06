package jp.cardsp.lab.car_spectrum

import android.Manifest
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import android.media.audiofx.DynamicsProcessing
import android.media.audiofx.EnvironmentalReverb
import android.media.audiofx.Visualizer
import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import kotlin.math.*

/** Opt-in synthetic audit, staged by audit_android_effects.py, never part of release. */
@RunWith(AndroidJUnit4::class)
class SourceEffectsAudit {
    @Test fun compareStandardEffectsWithTheRadioEqTarget() {
        val ins = InstrumentationRegistry.getInstrumentation()
        val context = ins.targetContext
        check(context.packageName.endsWith(".fixture"))
        val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        check(!audio.isMusicActive) { "Pause music before the synthetic audit" }
        val plan = JSONObject(context.assets.open("source_effect_audit.json").bufferedReader().readText())
        fun emit(data: JSONObject) { println("SOURCE_EFFECT_AUDIT " + data.put("run", plan.getString("run"))) }
        ins.uiAutomation.grantRuntimePermission(context.packageName, Manifest.permission.RECORD_AUDIO)
        val activity = ins.startActivitySync(Intent(context, EffectsTestActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        val track = AudioTrack.Builder().setAudioAttributes(AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_MEDIA).build()).setAudioFormat(AudioFormat.Builder()
            .setSampleRate(48000).setChannelMask(AudioFormat.CHANNEL_OUT_STEREO)
            .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
            .setTransferMode(AudioTrack.MODE_STATIC).setBufferSizeInBytes(192000).build()
        var capture: Visualizer? = null
        var effect: DynamicsProcessing? = null
        try {
            val rev = EnvironmentalReverb(0, track.audioSessionId)
            try {
                rev.decayTime = 1234
                rev.reflectionsLevel = (-1700).toShort()
                rev.reflectionsDelay = 29
                rev.reverbDelay = 37
                val p = rev.properties
                emit(JSONObject().put("kind", "reverb").put("engine", rev.descriptor.name)
                    .put("decay_requested_ms", 1234).put("decay_actual_ms", p.decayTime)
                    .put("reflection_requested_mb", -1700).put("reflection_actual_mb", p.reflectionsLevel.toInt())
                    .put("reflection_delay_requested_ms", 29).put("reflection_delay_actual_ms", p.reflectionsDelay)
                    .put("reverb_delay_requested_ms", 37).put("reverb_delay_actual_ms", p.reverbDelay))
            } finally { rev.release() }
            capture = Visualizer(0).also {
                it.captureSize = 1024; it.scalingMode = Visualizer.SCALING_MODE_AS_PLAYED; it.enabled = true
            }
            val waveform = ByteArray(1024)
            fun rms(frequency: Double): Double {
                if (track.state == AudioTrack.STATE_INITIALIZED) track.stop()
                val pcm = ShortArray(96000) { (sin(2 * PI * frequency * (it / 2) / 48000) * 6553).toInt().toShort() }
                check(track.write(pcm, 0, pcm.size) == pcm.size)
                check(track.reloadStaticData() == AudioTrack.SUCCESS)
                check(track.setLoopPoints(0, 48000, -1) == AudioTrack.SUCCESS)
                track.play(); SystemClock.sleep(max(180, plan.getLong("candidate_frame_ms") * 4 + 100))
                var sum = 0.0
                repeat(8) {
                    check(capture!!.getWaveForm(waveform) == Visualizer.SUCCESS)
                    val values = waveform.map { (it.toInt() and 255) - 128 }
                    val mean = values.average()
                    sum += values.sumOf { (it - mean).pow(2) } / values.size
                    SystemClock.sleep(20)
                }
                return sqrt(sum / 8)
            }
            val frequencies = plan.getJSONArray("frequencies")
            val modes = listOf("Flat", "Rock", "Pops", "Dance", "Vocal")
            for (candidate in listOf(false, true)) {
                effect?.release()
                val cuts = plan.getJSONArray(if (candidate) "dense_cutoffs" else "current_cutoffs")
                val builder = DynamicsProcessing.Config.Builder(
                    DynamicsProcessing.VARIANT_FAVOR_FREQUENCY_RESOLUTION, 2,
                    true, cuts.length(), false, 0, false, 0, false)
                if (candidate) builder.setPreferredFrameDuration(plan.getDouble("candidate_frame_ms").toFloat())
                effect = DynamicsProcessing(0, track.audioSessionId, builder.build())
                effect!!.enabled = true
                var baseline = List(frequencies.length()) { 0.0 }
                for (mode in modes) {
                    val gains = plan.getJSONObject(if (candidate) "dense_gains" else "current_gains").getJSONArray(mode)
                    for (i in 0 until cuts.length()) effect!!.setPreEqBandAllChannelsTo(i,
                        DynamicsProcessing.EqBand(true, cuts.getDouble(i).toFloat(), gains.getDouble(i).toFloat()))
                    val measured = List(frequencies.length()) { rms(frequencies.getDouble(it)) }
                    if (mode == "Flat") { baseline = measured; check(baseline.min() > 2) { "Output is too quiet to audit" } }
                    val delta = measured.indices.map { 20 * log10(measured[it] / baseline[it]) }
                    emit(JSONObject().put("kind", "eq").put("candidate", candidate).put("mode", mode)
                        .put("bands", cuts.length()).put("frame_requested_ms", effect!!.config.preferredFrameDuration)
                        .put("rms_lsb", JSONArray(measured)).put("gain_db", JSONArray(delta)))
                }
            }
        } finally {
            if (track.state == AudioTrack.STATE_INITIALIZED) track.stop()
            effect?.release(); capture?.release(); track.release()
            ins.runOnMainSync { activity.finish() }
        }
    }
}
