package jp.cardsp.lab.car_spectrum

import org.junit.Assert.*
import org.junit.Test
import kotlin.math.*

class KeyToneTest {
    @Test fun threeVolumesHaveSixDbStepsWithoutClippingOrChangingTheTone() {
        val tones = listOf("Low", "Mid", "High").map { KeyTone.pcm(48000, it) }
        val energy = tones.map { pcm -> pcm.sumOf { it.toDouble() * it } / pcm.size }
        assertEquals(4.0, energy[1] / energy[0], .01)
        assertEquals(4.0, energy[2] / energy[1], .01)
        assertTrue(tones.last().maxOf { abs(it.toInt()) } < 4200)
        assertTrue(tones.all { it.first().toInt() == 0 && abs(it.last().toInt()) < 80 })
    }
    @Test fun matchesTheWindowsToneWithoutAnAbruptEdgeAtCommonOutputRates() {
        for (rate in listOf(44100, 48000)) {
            val pcm = KeyTone.pcm(rate)
            assertEquals((rate * .060).roundToInt(), pcm.size)
            assertEquals(0, pcm.first().toInt())
            assertTrue(abs(pcm.last().toInt()) < 40)
            assertTrue(pcm.maxOf { abs(it.toInt()) } in 2040..2065)
            fun power(frequency: Double): Double {
                var real = 0.0; var imag = 0.0
                pcm.forEachIndexed { i, x ->
                    val phase = 2 * PI * frequency * i / rate
                    real += x * cos(phase); imag += x * sin(phase)
                }
                return real * real + imag * imag
            }
            assertTrue("2 kHz must dominate other tones", power(2000.0) > 1000 * power(1000.0))
            assertTrue(pcm.take(10).maxOf { abs(it.toInt()) } < 120)
        }
    }
}
