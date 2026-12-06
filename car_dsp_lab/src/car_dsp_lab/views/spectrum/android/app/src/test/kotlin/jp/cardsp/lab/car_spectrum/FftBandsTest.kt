package jp.cardsp.lab.car_spectrum

import org.junit.Assert.*
import org.junit.Test

class FftBandsTest {
    @Test fun signedFftBinsMapToMatchingFrequencyPairs() {
        val fft = ByteArray(1024)
        fft[2 * 21] = (-90).toByte() // 984 Hz at 48 kHz.
        val levels = FftBands.levels(fft, 48000)
        assertTrue(levels[8] > .8)
        assertTrue(levels.filterIndexed { i, _ -> i !in 8..9 }.all { it == 0.0 })
        for (i in 0..8) assertEquals(levels[2 * i], levels[2 * i + 1], 0.0)
    }
    @Test fun silenceAndInvalidRateDoNotFabricateMovement() {
        assertTrue(FftBands.levels(ByteArray(1024), 48000).all { it == 0.0 })
        assertTrue(FftBands.levels(ByteArray(4) { 127 }, 0).all { it == 0.0 })
    }
}
