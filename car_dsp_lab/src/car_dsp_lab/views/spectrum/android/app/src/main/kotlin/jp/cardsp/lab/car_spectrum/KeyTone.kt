package jp.cardsp.lab.car_spectrum

import kotlin.math.PI
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sin

/** Authored confirmation tone, matching Windows button_sound.py, not a device recording. */
object KeyTone {
    fun gain(level: String) = when (level) { "Low" -> .5; "High" -> 2.0; else -> 1.0 }
    fun pcm(rate: Int, level: String = "Mid"): ShortArray {
        require(rate >= 8000)
        val frames = (rate * .060).roundToInt()
        return ShortArray(frames) { i ->
            val t = i.toDouble() / rate
            val envelope = min(1.0, min(t / .004, (.060 - t) / .004)).coerceAtLeast(0.0)
            (sin(2 * PI * 2000 * t) * envelope * .063 * gain(level) * 32767).toInt().toShort()
        }
    }
}
