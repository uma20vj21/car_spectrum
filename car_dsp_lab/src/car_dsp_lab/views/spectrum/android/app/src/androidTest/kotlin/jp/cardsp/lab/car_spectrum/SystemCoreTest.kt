package jp.cardsp.lab.car_spectrum

import androidx.media3.common.C
import androidx.media3.common.audio.AudioProcessor.AudioFormat
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.json.JSONObject
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.*

@RunWith(AndroidJUnit4::class)
class SystemCoreTest {
    @Test fun settledVolumeTrackingMatchesForAppAndSystemKernels() {
        val rate=48000
        val input=DoubleArray(rate*10*2)
        for (i in input.indices step 2) {
            val seconds=i/2.0/rate
            val amplitude=when { seconds<4 -> .1; seconds<4.5 -> .5; seconds<6 -> .015; else -> .3 }
            val x=amplitude*sin(2*PI*1000*i/2/rate)
            input[i]=x; input[i+1]=x
        }
        val config=DspConfig(enabled=true,early=1.2,late=.8,echo=.3)
        val actual=NativeSystemDsp().reference(DspParameters.encode(config),rate,input)
        val expected=DspKernel(rate); expected.configure(config)
        var worst=0.0
        for (i in input.indices step 2) {
            expected.process(input[i],input[i+1])
            worst=max(worst,max(abs(expected.outputL-actual[i]),abs(expected.outputR-actual[i+1])))
        }
        assertTrue("Settled normalizer must match both sources: $worst",worst<1e-9)
        println("SYSTEM_VOLUME_PARITY seconds=10 max_error=$worst")
    }
    @Test fun nativeCoreMatchesExistingRadioReflectionsEchoEqAndDynamics() {
        val model = LabState(InstrumentationRegistry.getInstrumentation().targetContext)
        val native = NativeSystemDsp()
        var worst = 0.0; var configurations = 0
        fun compare(config: DspConfig, rate: Int) {
            val input = DoubleArray(rate * 3 * 2)
            for (frame in 0 until rate * 3) {
                val l = when {
                    frame == rate / 10 -> .8
                    frame < rate / 10 -> 0.0
                    frame < rate -> sin(2 * PI * 123 * frame / rate) * .03 + sin(2 * PI * 3001 * frame / rate) * .015
                    else -> 0.0
                }
                input[frame * 2] = l; input[frame * 2 + 1] = -l * .4
            }
            val actual = native.reference(DspParameters.encode(config), rate, input)
            val expected = DspKernel(rate); expected.configure(config)
            var error = 0.0
            for (i in input.indices step 2) {
                expected.process(input[i], input[i + 1])
                error = max(error, max(abs(expected.outputL - actual[i]), abs(expected.outputR - actual[i + 1])))
            }
            assertTrue("Native/reference mismatch rate=$rate config=$config max=$error", error < 1e-9)
            worst = max(worst, error); configurations++
        }
        for (preset in model.presets()) for (level in listOf("Low", "Mid", "High")) {
            compare(DspParameters.config(JSONObject(model.settings.toString()).put("nuance", level), preset, true, false), 48000)
        }
        for (rate in listOf(44100, 96000)) for (position in listOf("All", "Front Right", "Front Left", "Front", "Rear")) {
            compare(DspConfig(gains=doubleArrayOf(6.0,3.0,-2.0,1.0,-4.0,2.0,4.0,-1.0,3.0), enabled=true,
                early=1.7, late=1.2, taps=doubleArrayOf(51.0,97.0,159.0,243.0), decay=4.15, pre=72.0,
                echo=.52, feedback=.32, echoMs=333.0, position=position, room=1.23, compression=3, bassDb=3.0, trebleDb=-2.0), rate)
        }
        compare(DspConfig(att=true),48000)
        println("SYSTEM_CORE_EQUIVALENCE configurations=$configurations max_error=$worst")
    }
    @Test fun systemBypassPreservesEveryPcmByteAndResetsTheOldTailOnReturn() {
        val format = AudioFormat(48000,2,C.ENCODING_PCM_16BIT)
        val model = LabState(InstrumentationRegistry.getInstrumentation().targetContext)
        val processor = PcmProcessor()
        processor.configure(model.settings,model.preset(),true,false)
        processor.configure(format); processor.flush(); processor.systemBypass = true
        processor.queueInput(androidx.media3.common.audio.AudioProcessor.EMPTY_BUFFER)
        assertFalse(processor.output.hasRemaining())
        val pcm = ByteArray(4096) { (it * 37).toByte() }
        processor.queueInput(ByteBuffer.allocateDirect(pcm.size).put(pcm).also { it.flip() })
        val buffer = processor.output
        val result = ByteArray(buffer.remaining()).also { buffer.get(it) }
        assertArrayEquals(pcm,result)
        assertTrue(processor.diagnostics()["bypassed_for_system"] == true)
        assertEquals(0L,processor.diagnostics()["frames"])
        processor.systemBypass = false
        val silence = ByteBuffer.allocateDirect(4096).order(ByteOrder.nativeOrder())
        processor.queueInput(silence)
        assertTrue((processor.diagnostics()["frames"] as Long) > 0)
        assertEquals(pcm.size,result.size)
        processor.reset()
    }
}
