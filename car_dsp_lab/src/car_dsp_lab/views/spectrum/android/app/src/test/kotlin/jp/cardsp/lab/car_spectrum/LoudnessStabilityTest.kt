package jp.cardsp.lab.car_spectrum

import org.junit.Assert.*
import org.junit.Test
import kotlin.math.*

class LoudnessStabilityTest {
    @Test fun settledGainDoesNotChaseShortMusicalPhrases() {
        val meter=LoudnessMeter(48000)
        fun feed(seconds:Double,amplitude:Double) {
            repeat((seconds*48000).toInt()) { i -> val x=amplitude*sin(2*PI*1000*i/48000); meter.process(x,x) }
        }
        feed(4.0,.1)
        val before=meter.gainDb
        feed(.5,.5)
        assertTrue("Gain must not pump down by the old 12dB/s: $before -> ${meter.gainDb}",before-meter.gainDb < .751)
        val after=meter.gainDb
        feed(1.0,.015)
        assertTrue(abs(meter.gainDb-after)<=1.501)
    }
    @Test fun sourceResetNeverCarriesRadioBoostIntoMasteredMusic() {
        val meter=LoudnessMeter(48000)
        repeat(48000*8) { i -> val x=.012*sin(2*PI*1000*i/48000); meter.process(x,x) }
        assertTrue(meter.gainDb>15)
        meter.reset()
        assertEquals(0.0,meter.gainDb,0.0)
        assertNull(meter.inputLufs)
        repeat(48000) { i -> val x=.3*sin(2*PI*1000*i/48000); meter.process(x,x) }
        assertTrue("No carried +15dB boost",meter.gainDb<0)
    }
}
