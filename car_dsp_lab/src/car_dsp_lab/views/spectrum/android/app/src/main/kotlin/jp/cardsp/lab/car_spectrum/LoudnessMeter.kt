package jp.cardsp.lab.car_spectrum

import kotlin.math.*

/** Windows radio_level.py's K-weighted, gated 3 s loudness tracker.
 * The filters only measure PCM; one gain preserves stereo balance and spectrum. */
class LoudnessMeter(private val rate: Int) {
    private class Filter(b: DoubleArray, a: DoubleArray, rate: Int) {
        private val numerator: DoubleArray
        private val denominator: DoubleArray
        private var z1 = 0.0; private var z2 = 0.0
        init {
            // Inverse bilinear at 48 kHz, followed by bilinear at the source rate.
            fun retarget(v: DoubleArray): DoubleArray {
                val r = rate / 48000.0
                val n0 = v[0] + v[1] + v[2]
                val n1 = 2 * (v[0] - v[2]) * r
                val n2 = (v[0] - v[1] + v[2]) * r * r
                return doubleArrayOf(n0 + n1 + n2, 2 * (n0 - n2), n0 - n1 + n2)
            }
            val divisor = retarget(a)
            numerator = retarget(b).map { it / divisor[0] }.toDoubleArray()
            denominator = divisor.map { it / divisor[0] }.toDoubleArray()
        }
        fun process(x: Double): Double {
            val y = numerator[0] * x + z1
            z1 = numerator[1] * x - denominator[1] * y + z2
            z2 = numerator[2] * x - denominator[2] * y
            return y
        }
        fun reset() { z1=0.0; z2=0.0 }
    }
    private val shelf = Array(2) { Filter(
        doubleArrayOf(1.53512485958697, -2.69169618940638, 1.19839281085285),
        doubleArrayOf(1.0, -1.69065929318241, .73248077421585), rate) }
    private val highpass = Array(2) { Filter(doubleArrayOf(1.0, -2.0, 1.0),
        doubleArrayOf(1.0, -1.99004745483398, .99007225036621), rate) }
    private val window = DoubleArray(30)
    private val hop = max(1, rate / 10)
    private val absoluteGate = 10.0.pow((-50 + .691) / 10)
    private var index = 0; private var count = 0; private var energy = 0.0
    private var desired = 0.0
    private var audibleFrames = 0L
    private var settling = true
    fun reset() {
        for (filter in shelf + highpass) filter.reset()
        window.fill(0.0); index=0; count=0; energy=0.0; desired=0.0
        inputLufs=null; gainDb=0.0; audibleFrames=0; settling=true
    }
    var inputLufs: Double? = null; private set
    var gainDb = 0.0; private set
    fun process(left: Double, right: Double): Double {
        val l = highpass[0].process(shelf[0].process(left))
        val r = highpass[1].process(shelf[1].process(right))
        energy += l * l + r * r
        if (++count == hop) {
            val power = energy / hop
            window[index] = if (power > absoluteGate) power else 0.0
            index = (index + 1) % window.size
            count = 0; energy = 0.0
            var sum = 0.0; var audible = 0
            for (e in window) if (e > 0) { sum += e; audible++ }
            if (audible > 0) {
                val gate = sum / audible * .1
                sum = 0.0; audible = 0
                for (e in window) if (e >= gate) { sum += e; audible++ }
                inputLufs = -.691 + 10 * log10(sum / audible)
                if (power > absoluteGate) desired = (-18 - inputLufs!!).coerceIn(-24.0, 24.0)
                else desired = gainDb // Do not raise noise during silence.
                if (power > absoluteGate) audibleFrames += hop
                // Calibrate initially, then avoid chasing musical phrases.
                if (audibleFrames >= rate*2L && (abs(desired-gainDb) < .5 || audibleFrames >= rate*8L)) settling = false
            }
        }
        val difference = desired - gainDb
        if (settling || abs(difference) > .5)
            gainDb += difference.coerceIn((if (settling) -12.0 else -1.5) / rate, (if (settling) 3.0 else .5) / rate)
        return 10.0.pow(gainDb / 20)
    }
}
