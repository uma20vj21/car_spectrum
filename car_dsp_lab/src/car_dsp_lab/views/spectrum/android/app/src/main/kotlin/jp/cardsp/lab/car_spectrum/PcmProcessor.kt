package jp.cardsp.lab.car_spectrum

import androidx.media3.common.C
import androidx.media3.common.audio.AudioProcessor.AudioFormat
import androidx.media3.common.audio.AudioProcessor.UnhandledAudioFormatException
import androidx.media3.common.audio.BaseAudioProcessor
import org.json.JSONObject
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.*

class PcmProcessor : BaseAudioProcessor() {
    @Volatile private var pending = DspConfig()
    private var applied: DspConfig? = null
    private var kernel = DspKernel(48000)
    var rate = 48000; private set
    @Volatile var levels: List<Double> = List(18) { 0.0 }; private set
    private var meter = SpectrumMeter(48000)
    @Volatile var systemBypass = false
    private var wasBypassed = false
    @Volatile private var sourceRevision = 0L
    private var appliedRevision = 0L
    fun resetLoudness() { sourceRevision++ }
    fun configure(settings: JSONObject, preset: JSONObject, enabled: Boolean, att: Boolean) {
        pending = DspParameters.config(settings, preset, enabled, att)
    }
    override fun onConfigure(input: AudioFormat): AudioFormat {
        if (input.encoding != C.ENCODING_PCM_16BIT || input.channelCount !in 1..2) throw UnhandledAudioFormatException(input)
        rate = input.sampleRate
        return input
    }
    override fun onFlush() {
        kernel = DspKernel(rate)
        kernel.configure(pending)
        applied = pending
        meter = SpectrumMeter(rate)
        levels = List(18) { 0.0 }
    }
    override fun queueInput(input: ByteBuffer) {
        // Media3 also queues its shared EMPTY_BUFFER while draining. Asking
        // BaseAudioProcessor for a zero-sized output can return that same
        // singleton: put(input) would then throw "source buffer is this buffer".
        if (!input.hasRemaining()) return
        if (systemBypass) {
            val output = replaceOutputBuffer(input.remaining())
            output.put(input); output.flip(); wasBypassed = true
            return
        }
        if (wasBypassed) { onFlush(); wasBypassed = false }
        if (sourceRevision != appliedRevision) { kernel.resetLoudness(); appliedRevision=sourceRevision }
        val config = pending
        if (applied !== config) { kernel.configure(config); applied = config }
        val output = replaceOutputBuffer(input.remaining()).order(ByteOrder.nativeOrder())
        input.order(ByteOrder.nativeOrder())
        val channels = inputAudioFormat.channelCount
        while (input.remaining() >= channels * 2) {
            val l = input.short / 32768.0
            val r = if (channels == 2) input.short / 32768.0 else l
            kernel.process(l, r)
            val first = if (channels == 1) (kernel.outputL + kernel.outputR) * .5 else kernel.outputL
            output.putShort((first.coerceIn(-.999, .999) * 32767).roundToInt().toShort())
            if (channels == 2) output.putShort((kernel.outputR.coerceIn(-.999, .999) * 32767).roundToInt().toShort())
            if (meter.add(kernel.outputL, kernel.outputR)) levels = meter.levels
        }
        output.flip()
    }
    fun diagnostics(): Map<String, Any?> = mapOf("rate" to rate, "frames" to kernel.processedFrames, "peak" to kernel.peak, "bypassed_for_system" to systemBypass,
        "input_lufs" to kernel.inputLufs, "target_lufs" to -18.0, "normalization_gain_db" to kernel.gainDb,"limiter_gain_db" to kernel.limiterGainDb)
}
