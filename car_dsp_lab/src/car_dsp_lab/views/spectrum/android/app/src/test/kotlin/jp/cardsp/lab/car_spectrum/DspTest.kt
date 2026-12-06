package jp.cardsp.lab.car_spectrum

import kotlin.math.*
import org.junit.Assert.*
import org.junit.Test

class DspTest {
    @Test fun kWeightedLoudnessMatchesTheWindowsReference() {
        val meter = LoudnessMeter(48000)
        repeat(192000) { i ->
            val input = .1 * sin(2 * PI * 1000 * i / 48000)
            meter.process(input, input)
        }
        // Independently calculated using Python/SciPy RadioLeveler._measure.
        assertEquals(-19.99329560391052, meter.inputLufs!!, .001)
        assertEquals(1.99329560391052, meter.gainDb, .001)
        val gain = meter.gainDb
        repeat(192000) { meter.process(0.0, 0.0) }
        assertEquals(gain, meter.gainDb, .05)
    }
    @Test fun eqBoostIsMeasuredAtTheBandCenter() {
        val filter = Biquad().also { it.peak(48000, 60.0, 6.0) }
        var original = 0.0; var changed = 0.0
        repeat(96000) { frame ->
            val input = .01 * sin(2 * PI * 60 * frame / 48000)
            val output = filter.process(input)
            if (frame >= 48000) { original += input * input; changed += output * output }
        }
        assertEquals(6.0, 10 * log10(changed / original), .05)
    }
    @Test fun attReducesAmplitudeToOneTenthWithoutStoppingTheKernel() {
        val kernel = DspKernel(48000)
        kernel.configure(DspConfig())
        fun measure(start: Int): Double {
            var power = 0.0
            repeat(96000) { i ->
                val input = .2 * sin(2 * PI * 1000 * (start + i) / 48000)
                kernel.process(input, input)
                if (i >= 48000) power += kernel.outputL * kernel.outputL
            }
            return sqrt(power / 48000)
        }
        val original = measure(0)
        val frames = kernel.processedFrames
        kernel.configure(DspConfig(att = true))
        val attenuated = measure(96000)
        assertEquals(.1, attenuated / original, .002)
        assertTrue(kernel.processedFrames > frames)
    }
    @Test fun highSoundfieldAndBoostStayFiniteAndBelowTheCeiling() {
        val kernel = DspKernel(48000)
        kernel.configure(DspConfig(gains = DoubleArray(9) { 9.0 }, enabled = true,
            early = 4.0, late = 4.0, taps = doubleArrayOf(17.0, 31.0, 49.0), decay = 4.15,
            echo = 2.0, echoMs = 275.0, feedback = .48, compression = 3))
        repeat(144000) { i ->
            val input = .8 * sin(2 * PI * 120 * i / 48000)
            kernel.process(input, -input * .5)
            assertTrue(kernel.outputL.isFinite() && kernel.outputR.isFinite())
            assertTrue(max(abs(kernel.outputL), abs(kernel.outputR)) <= .900001)
        }
    }
    @Test fun stereoSpectrumRetainsOppositePhaseAndPairsAreIdentical() {
        val meter = SpectrumMeter(48000)
        repeat(1024) { i ->
            val input = .2 * sin(2 * PI * 1000 * i / 48000)
            meter.add(input, -input)
        }
        assertTrue(meter.levels[8] > .6)
        for (i in 0..8) assertEquals(meter.levels[2 * i], meter.levels[2 * i + 1], 0.0)
    }
}
