package jp.cardsp.lab.car_spectrum

import android.media.audiofx.AudioEffect
import android.media.audiofx.EnvironmentalReverb
import androidx.annotation.Keep

/** Select an insert implementation explicitly through the public NDK API.
 * Java EnvironmentalReverb(session=0) selects the auxiliary implementation. */
@Keep
class NativeReverb : AutoCloseable {
    companion object { init { System.loadLibrary("car_output_effect") } }
    private var handle = 0L
    var enabled = false; private set
    fun open() {
        val implementation = AudioEffect.queryEffects().firstOrNull {
            it.type == AudioEffect.EFFECT_TYPE_ENV_REVERB && it.connectMode == AudioEffect.EFFECT_INSERT
        } ?: throw UnsupportedOperationException("Insert reverb unavailable")
        handle = create(implementation.uuid.toString())
        check(handle != 0L)
    }
    fun configure(p: EnvironmentalReverb.Settings, on: Boolean) {
        check(set(handle, EnvironmentalReverb.PARAM_ROOM_LEVEL, p.roomLevel.toInt(), true))
        check(set(handle, EnvironmentalReverb.PARAM_ROOM_HF_LEVEL, p.roomHFLevel.toInt(), true))
        check(set(handle, EnvironmentalReverb.PARAM_DECAY_TIME, p.decayTime, false))
        check(set(handle, EnvironmentalReverb.PARAM_DECAY_HF_RATIO, p.decayHFRatio.toInt(), true))
        check(set(handle, EnvironmentalReverb.PARAM_REFLECTIONS_LEVEL, p.reflectionsLevel.toInt(), true))
        check(set(handle, EnvironmentalReverb.PARAM_REFLECTIONS_DELAY, p.reflectionsDelay, false))
        check(set(handle, EnvironmentalReverb.PARAM_REVERB_LEVEL, p.reverbLevel.toInt(), true))
        check(set(handle, EnvironmentalReverb.PARAM_REVERB_DELAY, p.reverbDelay, false))
        check(set(handle, EnvironmentalReverb.PARAM_DIFFUSION, p.diffusion.toInt(), true))
        check(set(handle, EnvironmentalReverb.PARAM_DENSITY, p.density.toInt(), true))
        check(enable(handle, on)); enabled = on
    }
    override fun close() { if (handle != 0L) destroy(handle); handle = 0; enabled = false }
    fun current() = handle != 0L && isEnabled(handle) == if (enabled) 1 else 0
    private external fun create(uuid: String): Long
    private external fun set(handle: Long, key: Int, value: Int, narrow: Boolean): Boolean
    private external fun enable(handle: Long, on: Boolean): Boolean
    private external fun isEnabled(handle: Long): Int
    private external fun destroy(handle: Long)
}
