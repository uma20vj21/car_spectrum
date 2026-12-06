package jp.cardsp.lab.car_spectrum

import kotlin.math.*

/** Portable PCM kernel. Android's streaming reverb is an authored first port,
 * not a claim of bit-for-bit equivalence with the Windows FIR generator. */
data class DspConfig(
    val gains: DoubleArray = DoubleArray(9), val enabled: Boolean = false,
    val att: Boolean = false, val early: Double = 0.0, val late: Double = 0.0,
    val taps: DoubleArray = DoubleArray(0), val decay: Double = 0.0,
    val pre: Double = 0.0, val echo: Double = 0.0, val feedback: Double = 0.0,
    val echoMs: Double = 0.0, val cutoff: Double = 6500.0,
    val dbb: Int = 2, val position: String = "All", val room: Double = 1.0,
    val compression: Int = 0, val bassDb: Double = 0.0,
    val trebleDb: Double = 0.0, val rear: Double = 1.0
)

class Biquad {
    private var b0 = 1.0; private var b1 = 0.0; private var b2 = 0.0
    private var a1 = 0.0; private var a2 = 0.0; private var z1 = 0.0; private var z2 = 0.0
    fun peak(rate: Int, frequency: Double, db: Double) {
        val a = 10.0.pow(db / 40.0)
        val w = 2 * PI * min(frequency, rate * .45) / rate
        val alpha = sin(w) / (2 * 1.25)
        val denom = 1 + alpha / a
        b0 = (1 + alpha * a) / denom; b1 = -2 * cos(w) / denom; b2 = (1 - alpha * a) / denom
        a1 = b1; a2 = (1 - alpha / a) / denom
    }
    fun lowpass(rate: Int, frequency: Double) {
        val w = 2 * PI * min(frequency, rate * .45) / rate
        val alpha = sin(w) / sqrt(2.0)
        val denom = 1 + alpha
        b0 = (1 - cos(w)) / (2 * denom); b1 = 2 * b0; b2 = b0
        a1 = -2 * cos(w) / denom; a2 = (1 - alpha) / denom
    }
    fun process(input: Double): Double {
        val output = b0 * input + z1
        z1 = b1 * input - a1 * output + z2
        z2 = b2 * input - a2 * output
        return output
    }
}

class DspKernel(val rate: Int) {
    private val bands = doubleArrayOf(60.0, 120.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0, 16000.0)
    private val filters = Array(2) { Array(9) { Biquad() } }
    private val bass = Array(2) { Biquad().also { it.lowpass(rate, 190.0) } }
    private val treble = Array(2) { Biquad().also { it.lowpass(rate, 3600.0) } }
    private var bassAmount = 0.0; private var trebleAmount = 0.0
    private val length = rate * 6
    private val dry = Array(2) { DoubleArray(length) }
    private val tank = Array(2) { DoubleArray(length) }
    private var cursor = 0
    private var config = DspConfig()
    private var offsets = IntArray(0)
    private var tapGains = DoubleArray(0)
    private var low = 0.0
    private var tailL = 0.0; private var tailR = 0.0
    private var wetGain = 0.0
    private var attGain = 1.0
    private var envelope = 0.0
    private var compGain = 1.0
    private val loudness = LoudnessMeter(rate)
    private val envelopeRelease = exp(-1.0 / (rate * .15))
    private val gainRise = 1 - exp(-1.0 / (rate * .05))
    private val wetRise = 1 - exp(-1.0 / (rate * .04))
    private val attRise = 1 - exp(-1.0 / (rate * .015))
    private val limiterRise = 1 - envelopeRelease
    private var delays = IntArray(4)
    private var decayFeedback = DoubleArray(4)
    private var damping = 1.0
    private var bassPole = 0.0
    private var pre = 1
    private var echoOffsets = IntArray(6)
    private var echoGains = DoubleArray(6)
    private var seatOffset = 1
    private var compSlope = 0.0
    private val lookahead = max(1, (rate * .005).toInt())
    private val output = Array(2) { DoubleArray(lookahead + 1) }
    private val peakValues = DoubleArray(lookahead + 2)
    private val peakTimes = LongArray(lookahead + 2)
    private var peakHead = 0; private var peakTail = 0; private var sample = 0L
    private var limiter = 1.0
    var outputL = 0.0; private set
    var outputR = 0.0; private set
    var gainDb = 0.0; private set
    val inputLufs: Double? get() = loudness.inputLufs
    fun resetLoudness() { loudness.reset(); gainDb = 0.0 }
    val limiterGainDb: Double get() = 20 * log10(max(limiter,1e-12))
    var processedFrames = 0L; private set
    var peak = 0.0; private set

    fun configure(value: DspConfig) {
        config = value
        bassAmount = 10.0.pow(value.bassDb / 20) - 1
        trebleAmount = 10.0.pow(value.trebleDb / 20) - 1
        for (c in 0..1) for (band in 0..8) filters[c][band].peak(rate, bands[band], value.gains[band])
        val list = mutableListOf<Pair<Int, Double>>()
        for (repeat in 0..2) for (tap in value.taps) {
            list += Pair(max(1, (tap * value.room * (1 + .032 * repeat) * rate / 1000).toInt()), .20 * .83.pow(list.size))
        }
        offsets = list.map { min(it.first, length - 1) }.toIntArray()
        tapGains = list.map { it.second }.toDoubleArray()
        delays = IntArray(4) { max(1, ((.0297 + .0113 * it) * value.room * rate).toInt()) }
        decayFeedback = DoubleArray(4) { if (value.decay > 0) exp(-6.9078 * delays[it] / (rate * value.decay)) else 0.0 }
        damping = 1 - exp(-2 * PI * min(value.cutoff, rate * .4) / rate)
        bassPole = 1 - exp(-2 * PI * doubleArrayOf(70.0, 140.0, 280.0)[value.dbb.coerceIn(1, 3) - 1] / rate)
        pre = min(length - 1, max(1, (value.pre * rate / 1000).toInt()))
        echoOffsets = IntArray(6) { min(length - 1, max(1, (value.echoMs * value.room * (it + 1) * rate / 1000).toInt())) }
        echoGains = DoubleArray(6) { value.echo * value.feedback.pow(it) }
        seatOffset = max(1, (.00065 * value.room * rate).toInt())
        compSlope = doubleArrayOf(0.0, .25, .45, .65)[value.compression.coerceIn(0, 3)]
    }
    private fun read(array: DoubleArray, offset: Int): Double = array[(cursor - offset + length) % length]

    fun process(left: Double, right: Double) {
        val normalization = loudness.process(left, right)
        gainDb = loudness.gainDb
        var l = left * normalization; var r = right * normalization
        val bl = bass[0].process(l); val br = bass[1].process(r)
        val hl = treble[0].process(l); val hr = treble[1].process(r)
        l += bl * bassAmount + (l - hl) * trebleAmount
        r += br * bassAmount + (r - hr) * trebleAmount
        for (band in 0..8) { l = filters[0][band].process(l); r = filters[1][band].process(r) }
        dry[0][cursor] = l; dry[1][cursor] = r
        var wl = 0.0; var wr = 0.0
        for (i in offsets.indices) {
            val pan = if (i % 2 == 0) .72 else -.72
            val sum = (read(dry[0], offsets[i]) + read(dry[1], offsets[i])) * .5
            wl += sum * tapGains[i] * (1 - pan) * config.early
            wr += sum * tapGains[i] * (1 + pan) * config.early
        }
        var tl = 0.0; var tr = 0.0
        for (i in 0..3) {
            val delay = delays[i]
            val feedback = decayFeedback[i]
            tl += read(tank[0], delay) * feedback * .25
            tr += read(tank[1], delay + min(13, delay / 2)) * feedback * .25
        }
        tailL += damping * (tl - tailL); tailR += damping * (tr - tailR)
        tank[0][cursor] = read(dry[0], pre) * .12 + tailR * .96
        tank[1][cursor] = read(dry[1], pre) * .12 + tailL * .96
        wl += tailL * config.late; wr += tailR * config.late
        if (config.echoMs > 0) for (i in 1..6) {
            val delay = echoOffsets[i - 1]
            val gain = echoGains[i - 1]
            wl += read(dry[i % 2], delay) * gain
            wr += read(dry[(i + 1) % 2], delay) * gain
        }
        wl *= config.rear; wr *= config.rear
        val active = config.enabled && (config.early != 0.0 || config.late != 0.0)
        wetGain += ((if (active) 1.0 else 0.0) - wetGain) * wetRise
        wetGain = wetGain.coerceIn(0.0, 1.0)
        low += bassPole * ((l + r) * .5 - low)
        l += wetGain * (wl + .2 * low); r += wetGain * (wr + .2 * low)
        if (config.enabled) {
            when (config.position) {
                "Front Right" -> r = read(dry[1], seatOffset) + wetGain * wr
                "Front Left" -> l = read(dry[0], seatOffset) + wetGain * wl
                "Front", "Rear" -> {
                    val offset = max(1, ((if (config.position == "Front") .0002 else .0008) * config.room * rate).toInt())
                    l = read(dry[0], offset) + wetGain * (wl + .2 * low)
                    r = read(dry[1], offset) + wetGain * (wr + .2 * low)
                }
            }
            val step = config.compression.coerceIn(0, 3)
            envelope = max(max(abs(l), abs(r)), envelope * envelopeRelease)
            val db = 20 * log10(max(envelope, 1e-12))
            val lift = min(3.0 * step, max(0.0, (-18 - db) * compSlope)) * ((db + 80) / 20).coerceIn(0.0, 1.0)
            val target = 10.0.pow(lift / 20)
            compGain = min(target, compGain + gainRise * (target - compGain))
            l *= compGain; r *= compGain
        }
        val amplitude = max(abs(l), abs(r))
        while (peakHead != peakTail && peakTimes[peakHead] < sample - lookahead) peakHead = (peakHead + 1) % peakValues.size
        while (peakHead != peakTail && peakValues[(peakTail - 1 + peakValues.size) % peakValues.size] <= amplitude) peakTail = (peakTail - 1 + peakValues.size) % peakValues.size
        peakValues[peakTail] = amplitude; peakTimes[peakTail] = sample
        peakTail = (peakTail + 1) % peakValues.size
        val target = min(1.0, .90 / max(peakValues[peakHead], 1e-12))
        limiter = min(target, limiter + limiterRise * (target - limiter))
        val slot = (sample % output[0].size).toInt()
        output[0][slot] = l; output[1][slot] = r
        attGain += ((if (config.att) .1 else 1.0) - attGain) * attRise
        outputL = output[0][(slot + 1) % output[0].size] * limiter * attGain
        outputR = output[1][(slot + 1) % output[1].size] * limiter * attGain
        peak = max(peak, max(abs(outputL), abs(outputR)))
        sample++; processedFrames++; cursor = (cursor + 1) % length
    }
}
