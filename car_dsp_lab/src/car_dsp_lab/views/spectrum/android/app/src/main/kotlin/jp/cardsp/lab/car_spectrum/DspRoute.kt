package jp.cardsp.lab.car_spectrum

/** A request for the authored kernel must never silently select platform reverb. */
data class DspRoute(val sharedRequested: Boolean, val sharedConnected: Boolean,
                    val compatibilityRequested: Boolean, val sessionEqRequested: Boolean) {
    val compatibilityAllowed get() = !sharedRequested && !sharedConnected && compatibilityRequested
    val sessionEqAllowed get() = !sharedRequested && !sharedConnected && !compatibilityAllowed && sessionEqRequested
    fun mode(external: Boolean) = when {
        sharedConnected -> "shared_pcm"
        !external -> "app_pcm"
        sharedRequested -> "shared_unavailable"
        compatibilityAllowed -> "android_approximation"
        sessionEqAllowed -> "session_eq_only"
        else -> "unprocessed"
    }
}
