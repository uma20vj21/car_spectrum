package jp.cardsp.lab.car_spectrum

import kotlin.math.*

/** Android Visualizer's signed, packed FFT; two bars represent each frequency. */
object FftBands {
    private val edges = doubleArrayOf(42.4, 84.9, 173.2, 353.6, 707.1, 1414.2, 2828.4, 5656.9, 11313.7, 22627.4)
    fun levels(fft: ByteArray, rate: Int): List<Double> {
        if (fft.size < 4 || rate <= 0) return List(18) { 0.0 }
        return List(9) { band ->
            val first = max(1, ceil(edges[band] * fft.size / rate).toInt())
            val last = min(fft.size / 2 - 1, floor(edges[band + 1] * fft.size / rate).toInt())
            var power = 0.0
            for (bin in first..last) {
                val real = fft[2 * bin].toInt().toDouble()
                val imag = fft[2 * bin + 1].toInt().toDouble()
                power += real * real + imag * imag
            }
            val amplitude = sqrt(power) / 128
            if (amplitude == 0.0) 0.0 else ((20 * log10(amplitude) + 48) / 48).coerceIn(0.0, 1.0)
        }.flatMap { listOf(it, it) }
    }
}
