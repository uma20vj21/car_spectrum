package jp.cardsp.lab.car_spectrum

import kotlin.math.*

/** Stereo powers are combined, so opposite-phase channels cannot cancel. */
class SpectrumMeter(private val rate: Int) {
    private val frequencies = doubleArrayOf(60.0, 120.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0, 16000.0)
    private val samples = Array(2) { DoubleArray(1024) }
    private val window = DoubleArray(1024) { .5 - .5 * cos(2 * PI * it / 1024) }
    private val coefficients = DoubleArray(9) { 2 * cos(2 * PI * frequencies[it] / rate) }
    private var position = 0
    var levels: List<Double> = List(18) { 0.0 }; private set
    fun add(left: Double, right: Double): Boolean {
        samples[0][position] = left; samples[1][position] = right
        if (++position != 1024) return false
        position = 0
        val result = DoubleArray(18)
        for (band in frequencies.indices) {
            if (frequencies[band] >= rate * .5) continue
            val coefficient = coefficients[band]
            var power = 0.0
            for (channel in 0..1) {
                var s1 = 0.0; var s2 = 0.0
                for (i in samples[channel].indices) {
                    val value = samples[channel][i] * window[i] + coefficient * s1 - s2
                    s2 = s1; s1 = value
                }
                power += max(0.0, s1 * s1 + s2 * s2 - coefficient * s1 * s2) * .5
            }
            val amplitude = sqrt(power) * 4 / 1024
            val level = ((20 * log10(max(amplitude, 1e-6)) + 60) / 60).coerceIn(0.0, 1.0)
            result[band * 2] = level; result[band * 2 + 1] = level
        }
        levels = result.toList()
        return true
    }
}
