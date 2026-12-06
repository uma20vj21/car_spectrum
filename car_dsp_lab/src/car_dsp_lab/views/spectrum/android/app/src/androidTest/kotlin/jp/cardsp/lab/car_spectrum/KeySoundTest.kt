package jp.cardsp.lab.car_spectrum

import android.content.Context
import android.media.AudioManager
import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Assume.assumeFalse
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class KeySoundTest {
    @Test fun disabledPreferencePersistsAndBackendNeverPlaysIt() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        check(context.packageName.endsWith(".fixture"))
        var failure: Throwable? = null
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            try {
                val engine = RadioEngine.get(context)
                val previous = engine.model.users.optBoolean("key_sounds", true)
                val previousLevel = engine.model.users.optString("key_sound_level", "Mid")
                try {
                    engine.command("user_settings", mapOf("key_sounds" to false))
                    val before = (engine.state()["button_sound"] as Map<*, *>)["plays"]
                    engine.command("key_sound", emptyMap<Any, Any>())
                    assertEquals(before, (engine.state()["button_sound"] as Map<*, *>)["plays"])
                    assertFalse(LabState(context).users.getBoolean("key_sounds"))
                    for (level in listOf("Low", "Mid", "High")) {
                        engine.command("user_settings", mapOf("key_sound_level" to level))
                        assertEquals(level, LabState(context).users.getString("key_sound_level"))
                        engine.command("key_sound", emptyMap<Any, Any>())
                        assertEquals(before, (engine.state()["button_sound"] as Map<*, *>)["plays"])
                    }
                    try {
                        engine.command("user_settings", mapOf("key_sound_level" to "Invalid"))
                        fail("Invalid sound volume must be rejected")
                    } catch (_: IllegalArgumentException) { }
                } finally { engine.command("user_settings", mapOf("key_sounds" to previous, "key_sound_level" to previousLevel)) }
            } catch (error: Throwable) { failure = error }
        }
        failure?.let { throw it }
    }

    @Test fun playsRealPcmWithoutDisablingTheMusicEffectsIncludingStandardOutputs() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        assumeFalse("Do not alter another playing source", audio.isMusicActive)
        val model = LabState(context)
        val fx = OutputDsp()
        val sound = KeySound()
        fun awaitPcm() {
            // Emulator cold-boot / 16-KiB userspace scheduling is asynchronous.
            // Require a real playback-head advance rather than a fixed 120-ms deadline.
            SystemClock.sleep(120)
            val deadline=SystemClock.elapsedRealtime()+2000
            while (sound.framesPlayed()==0 && SystemClock.elapsedRealtime()<deadline) SystemClock.sleep(20)
            assertTrue("PCM must actually play: ${sound.status()}",sound.framesPlayed()>0)
        }
        try {
            val preset = model.presets().first { it.getString("name") == "Church" }
            fx.synchronize(true, true, model.settings, preset, true, false)
            assertTrue(fx.fieldActive())
            assertFalse(sound.play(false, true))
            val played = sound.play(true, true)
            assertTrue("UI sound: ${sound.status()}", played)
            if (sound.status()["low_latency"] == false)
                assertTrue(sound.status()["message"].toString().contains("操作音にも"))
            assertTrue(sound.sessionId() > 0)
            awaitPcm()
            for (level in listOf("Low", "Mid", "High")) {
                assertTrue(sound.play(true, true, level))
                assertEquals(level, sound.status()["volume_level"])
                awaitPcm()
                assertTrue(fx.fieldActive())
            }
            assertTrue("BEEP must not disable global music DSP", fx.fieldActive())
            println("BEEP VERIFIED: ${sound.status()} frames=${sound.framesPlayed()} DSP=${fx.status()}")
            sound.close()
            assertEquals(-1, sound.sessionId())
        } finally { sound.close(); fx.close() }
    }
}
