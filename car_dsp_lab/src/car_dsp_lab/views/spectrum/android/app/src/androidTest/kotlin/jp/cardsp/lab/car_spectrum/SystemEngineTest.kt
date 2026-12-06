package jp.cardsp.lab.car_spectrum

import android.content.ComponentName
import android.content.Intent
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SystemEngineTest {
    private val ins = InstrumentationRegistry.getInstrumentation()
    private fun <T> main(block: () -> T): T {
        var value: T? = null
        ins.runOnMainSync { value = block() }
        @Suppress("UNCHECKED_CAST") return value as T
    }
    @Test fun backgroundControllerKeepsOneProcessorForEverySourceAndReleasesOnOff() {
        val probe = SystemDsp()
        assumeTrue("Dedicated registered system image required",probe.installed)
        val context = ins.targetContext
        check(context.packageName.endsWith(".fixture"))
        val activity = ins.startActivitySync(Intent(context,EffectsTestActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        val engine = main { RadioEngine.get(context) }
        val ownedFile = java.io.File(context.cacheDir,"system_engine_owned.wav")
        val input = OwnedAudioActivity.samples()
        val wav = java.nio.ByteBuffer.allocate(44+input.size*2).order(java.nio.ByteOrder.LITTLE_ENDIAN)
        wav.put("RIFF".toByteArray()).putInt(36+input.size*2).put("WAVEfmt ".toByteArray()).putInt(16)
            .putShort(1).putShort(2).putInt(48000).putInt(192000).putShort(4).putShort(16).put("data".toByteArray()).putInt(input.size*2)
        input.forEach { wav.putShort(it) }; ownedFile.writeBytes(wav.array())
        try {
            main {
                engine.command("user_settings",mapOf("key_sounds" to false,"system_dsp" to true,"external_dsp" to true,"external_eq" to true))
                engine.command("settings",mapOf("preset_key" to engine.model.presets().first { it.getString("name")=="Church" }.getString("key")))
                if (!engine.model.enabled) engine.command("dsp_cycle", emptyMap<Any,Any>())
                assertTrue(engine.systemDsp.connected())
                assertTrue(engine.dsp.systemBypass)
                assertFalse(engine.outputDsp.connected())
                assertFalse(engine.externalEq.enabled)
                engine.library.add(listOf(mapOf("id" to "system_engine_owned","uri" to ownedFile.toURI().toString(),"title" to "OWNED PCM","artist" to "TEST")))
                engine.command("library_play",mapOf("id" to "system_engine_owned"))
            }
            val deadline = android.os.SystemClock.elapsedRealtime() + 8000
            while (!main { engine.player.isPlaying || engine.player.playerError != null } && android.os.SystemClock.elapsedRealtime() < deadline) Thread.sleep(50)
            Thread.sleep(1300)
            val ownState = main { engine.state() }
            main {
                assertTrue("Shared ExoPlayer sink must be playing: ${engine.player.playerError}",engine.player.isPlaying)
                assertEquals("App PCM kernel must be bypassed",0L,engine.dsp.diagnostics()["frames"])
                assertTrue((engine.systemDsp.snapshot()["frames"] as Long) > 48000)
                engine.command("music_select",mapOf("provider" to "apple"))
                engine.uiVisible = false
            }
            context.startActivity(Intent().setComponent(ComponentName(ins.context.packageName,OwnedAudioActivity::class.java.name)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            Thread.sleep(2200)
            val state = main { engine.systemDsp.snapshot() }
            val diagnosticFile=java.io.File(context.filesDir,"logs/audio_diagnostics.json")
            // Discard the old app-PCM diagnostic and require a fresh automatic
            // background report while the foreign UID player owns playback.
            diagnosticFile.delete()
            val ownShared = ownState["system_dsp"] as Map<*,*>
            assertEquals("Source selection must preserve the exact DSP configuration",ownShared["config_crc"],state["config_crc"])
            assertTrue("Source change must reset only loudness history",(state["source_revision"] as Long) > (ownShared["source_revision"] as Long))
            assertTrue("Foreign source must continue through the background controller: $state",(state["frames"] as? Long ?: 0) > 48000)
            assertTrue((state["levels"] as List<*>).isNotEmpty())
            assertEquals("Common DSP activity must not depend on notification access",true,main { engine.state()["pc_active"] })
            ins.uiAutomation.executeShellCommand("dumpsys activity services ${context.packageName}").use { file ->
                val dump = java.io.FileInputStream(file.fileDescriptor).bufferedReader().readText()
                assertTrue(dump.contains("SystemDspService"))
                assertTrue(dump.contains("isForeground=true"))
            }
            Thread.sleep(6000)
            assertTrue("External playback needs fresh numeric diagnostics",diagnosticFile.isFile)
            val diagnostic=org.json.JSONObject(diagnosticFile.readText())
            assertEquals("apple",diagnostic.getJSONObject("audio_path").getString("source"))
            assertEquals("shared_pcm",diagnostic.getJSONObject("audio_path").getString("mode"))
            assertTrue(diagnostic.getJSONObject("pcm").getBoolean("bypassed_for_system"))
            assertTrue("External codec must not reuse radio metadata",diagnostic.getJSONObject("audio_format").isNull("mime"))
            assertEquals(diagnostic.getJSONObject("system_dsp").getJSONArray("levels").toString(),diagnostic.getJSONArray("levels").toString())
            main {
                engine.command("user_settings",mapOf("system_dsp" to false,"external_dsp" to false,"external_eq" to false))
                assertFalse(engine.systemDsp.connected())
                assertFalse(engine.dsp.systemBypass)
            }
            java.io.File(context.filesDir,"system_engine.json").writeText(org.json.JSONObject(mapOf("own" to ownState,"external" to state,"same_config" to true,"app_kernel_frames" to 0,"background" to true,"off_releases" to true)).toString(2))
            println("SYSTEM_ENGINE background=true single_processor=true off_releases=true same_config=true real_exoplayer=true")
        } finally {
            main { engine.command("user_settings",mapOf("system_dsp" to false,"external_dsp" to false,"external_eq" to false)); activity.finish() }
            ownedFile.delete()
        }
    }
}
