package jp.cardsp.lab.car_spectrum

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.media.AudioManager
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder

@RunWith(AndroidJUnit4::class)
class SystemOutputTest {
    @Test fun registeredOutputProcessesAnotherUidAndOurBypassedPcm() {
        val ins = InstrumentationRegistry.getInstrumentation()
        val context = ins.targetContext
        val fx = SystemDsp()
        assumeTrue("Registered system module is required", fx.installed)
        check(context.packageName.endsWith(".fixture"))
        val phase = InstrumentationRegistry.getArguments().getString("phase", "church")
        check(phase in listOf("dry", "bypass", "church", "rock", "att", "own_church"))
        val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        assumeTrue("Do not interrupt another source", !audio.isMusicActive)
        val volume = audio.getStreamVolume(AudioManager.STREAM_MUSIC)
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC), 0)
        val model = LabState(context)
        val settings = JSONObject(model.settings.toString()).put("nuance", "Mid").put("compression", 0)
            .put("bass", 0).put("treble", 0).put("position", "All")
        val preset = model.presets().first { it.getString("name") == "Church" }
        val config = DspParameters.config(settings, preset, phase in listOf("church", "own_church"), phase == "att")
            .copy(gains=if (phase == "rock") doubleArrayOf(6.0,5.0,1.0,-2.0,-1.0,-1.0,-1.0,0.0,2.0) else DoubleArray(9), bassDb=0.0, trebleDb=0.0)
        val directory = File(context.filesDir,"system_test").also { it.mkdirs() }
        val input = OwnedAudioActivity.samples()
        val source = DoubleArray(input.size) { input[it] / 32768.0 }
        val expected = if (phase == "dry") source else NativeSystemDsp().reference(DspParameters.encode(config),48000,source)
        File(directory,"$phase.expected.f64").writeBytes(ByteBuffer.allocate(expected.size * 8).order(ByteOrder.LITTLE_ENDIAN).also { buffer -> expected.forEach { buffer.putDouble(it) } }.array())
        var own: android.media.AudioTrack? = null
        try {
            if (phase != "dry") {
                fx.synchronize(true,config)
                assertTrue("Global effect must enable: ${fx.snapshot()}",fx.connected())
            }
            if (phase == "own_church") {
                val processor = PcmProcessor().also { it.configure(settings,preset,true,false); it.systemBypass=true }
                processor.configure(androidx.media3.common.audio.AudioProcessor.AudioFormat(48000,2,androidx.media3.common.C.ENCODING_PCM_16BIT)); processor.flush()
                val pcm = ByteBuffer.allocateDirect(input.size * 2).order(ByteOrder.nativeOrder()).also { buffer -> input.forEach { buffer.putShort(it) }; buffer.flip() }
                processor.queueInput(pcm)
                val output = processor.output
                own = OwnedAudioActivity.makeTrack()
                assertEquals(input.size * 2, own.write(output,output.remaining(),android.media.AudioTrack.WRITE_BLOCKING))
                own.play(); processor.reset()
            } else {
                val testPackage = ins.context.packageName
                val info = context.packageManager.getApplicationInfo(testPackage,0)
                assertNotEquals("The audio source must have a different UID",context.applicationInfo.uid,info.uid)
                context.startActivity(Intent().setComponent(ComponentName(testPackage,OwnedAudioActivity::class.java.name))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            }
            Thread.sleep(4000)
            val snapshot = fx.snapshot()
            if (phase != "dry") {
                assertTrue("Real mixer frames must advance: $snapshot",(snapshot["frames"] as? Long ?: 0) > 48000)
                // Tail waveform is measured after the OS mixer by the SDK RPC
                // harness; the UI meter intentionally gates inaudible levels.
            }
            Thread.sleep(4200)
            File(directory,"$phase.json").writeText(JSONObject(snapshot + mapOf("phase" to phase,"source_uid" to (if (phase=="own_church") context.applicationInfo.uid else context.packageManager.getApplicationInfo(ins.context.packageName,0).uid))).toString(2))
            println("SYSTEM_OUTPUT phase=$phase state=$snapshot")
        } finally {
            own?.release(); fx.close()
            audio.setStreamVolume(AudioManager.STREAM_MUSIC,volume,0)
        }
    }
}
