package jp.cardsp.lab.car_spectrum

import android.content.Context
import android.content.Intent
import android.media.AudioManager
import android.os.SystemClock
import androidx.media3.common.C
import androidx.media3.common.audio.AudioProcessor.AudioFormat
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeFalse
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.*

@RunWith(AndroidJUnit4::class)
class LibraryPlaybackTest {
    private val ins = InstrumentationRegistry.getInstrumentation()
    private fun <T> main(block: () -> T): T {
        var value: T? = null; var error: Throwable? = null
        ins.runOnMainSync { try { value = block() } catch (failure: Throwable) { error = failure } }
        error?.let { throw it }
        @Suppress("UNCHECKED_CAST") return value as T
    }
    @Test fun sharedPcmPreservesEverySoundFieldAndLevel() {
        val model = LabState(ins.targetContext)
        var count = 0
        for (preset in model.presets()) for (level in listOf("Low", "Mid", "High")) {
            val settings = JSONObject(model.settings.toString()).put("nuance", level)
            val processors = List(2) { PcmProcessor().also {
                it.configure(settings, preset, true, false)
                it.configure(AudioFormat(48000, 2, C.ENCODING_PCM_16BIT)); it.flush()
            } }
            // Decoder packet boundaries differ between streams and local files.
            // They must never reset the reverb/echo/filter state.
            val outputs = processors.mapIndexed { index, processor ->
                val chunk = if (index == 0) 997 else 2048
                val result = ByteArrayOutputStream()
                var cursor = 0
                while (cursor < 48000) {
                    val countFrames = min(chunk, 48000 - cursor)
                    val input = ByteBuffer.allocateDirect(countFrames * 4).order(ByteOrder.nativeOrder())
                    repeat(countFrames) { offset ->
                        val frame = cursor + offset
                        val sample = if (frame == 4000) 9000 else (sin(frame * 2 * PI * 440 / 48000) * 300).toInt()
                        input.putShort(sample.toShort()); input.putShort((sample / 2).toShort())
                    }
                    input.flip(); processor.queueInput(input)
                    val buffer = processor.output
                    val bytes = ByteArray(buffer.remaining()).also { buffer.get(it) }
                    result.write(bytes)
                    cursor += countFrames
                }
                result.toByteArray()
            }
            assertArrayEquals("${preset.getString("name")} $level", outputs[0], outputs[1])
            count++
            processors.forEach { it.reset() }
        }
        println("SHARED_PCM_EQUIVALENCE configurations=$count frames_per_configuration=48000")
    }

    @Test fun realLibraryQueueSurvivesBrowsingBackgroundAndReselect() {
        val context = ins.targetContext
        check(context.packageName.endsWith(".fixture"))
        assumeFalse((context.getSystemService(Context.AUDIO_SERVICE) as AudioManager).isMusicActive)
        val activity = ins.startActivitySync(Intent(context, EffectsTestActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        val file = File(context.cacheDir, "owned_library_test.wav")
        val frames = 48000 * 12
        val bytes = ByteBuffer.allocate(44 + frames * 4).order(ByteOrder.LITTLE_ENDIAN)
        bytes.put("RIFF".toByteArray()).putInt(36 + frames * 4).put("WAVEfmt ".toByteArray()).putInt(16)
            .putShort(1).putShort(2).putInt(48000).putInt(192000).putShort(4).putShort(16)
            .put("data".toByteArray()).putInt(frames * 4)
        repeat(frames) { val sample = (sin(it * 2 * PI * 440 / 48000) * 400).toInt().toShort(); bytes.putShort(sample).putShort(sample) }
        file.writeBytes(bytes.array())
        val engine = main { RadioEngine.get(context) }
        val settings = JSONObject(engine.model.settings.toString())
        val wasEnabled = engine.model.enabled
        try {
            main {
                engine.library.add(listOf("one", "two").map { mapOf("id" to it, "uri" to file.toURI().toString(), "title" to "OWNED $it", "artist" to "TEST") })
                engine.command("music_select", mapOf("provider" to "local"))
                engine.command("dsp_cycle", emptyMap<Any, Any>())
                engine.command("library_play", mapOf("id" to "one"))
            }
            val deadline = SystemClock.elapsedRealtime() + 8000
            while (!main { engine.player.isPlaying } && SystemClock.elapsedRealtime() < deadline) SystemClock.sleep(50)
            main {
                assertTrue("Real AudioSink must play", engine.player.isPlaying)
                assertEquals("radio_pcm", (engine.state()["library"] as Map<*, *>)["dsp_path"])
                assertTrue(engine.state()["effects_available"] == true)
                assertFalse(engine.outputDsp.connected()) // Never double-process owned PCM.
                assertEquals("one", engine.player.currentMediaItem?.mediaId)
                engine.uiVisible = false
            }
            val before = main { engine.player.currentPosition }
            SystemClock.sleep(500)
            main {
                assertTrue(engine.player.currentPosition > before)
                assertTrue((engine.dsp.diagnostics()["frames"] as Long) > 0)
                val position = engine.player.currentPosition
                engine.command("music_select", mapOf("provider" to "local"))
                assertTrue(engine.player.isPlaying)
                assertTrue(engine.player.currentPosition >= position)
                engine.command("media", mapOf("action" to "next"))
                assertEquals("two", engine.player.currentMediaItem?.mediaId)
                engine.command("media", mapOf("action" to "toggle"))
                assertFalse(engine.player.playWhenReady)
                engine.command("media", mapOf("action" to "att"))
                assertTrue((engine.state()["media"] as Map<*, *>)["att_available"] == true)
                engine.command("library_remove", mapOf("id" to "one"))
                assertFalse(engine.library.items().any { it["id"] == "one" })
                assertTrue(file.exists())
            }
        } finally {
            main {
                engine.command("radio_stop", emptyMap<Any, Any>())
                engine.model.update(settings); engine.model.enabled = wasEnabled; engine.model.attenuated = false
                engine.command("state", emptyMap<Any, Any>())
                engine.library.remove("one"); engine.library.remove("two")
                activity.finish()
            }
            file.delete()
        }
    }
}
