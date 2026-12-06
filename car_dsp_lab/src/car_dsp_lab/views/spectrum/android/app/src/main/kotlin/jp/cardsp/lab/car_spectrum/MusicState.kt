package jp.cardsp.lab.car_spectrum

import android.media.session.PlaybackState

/** Capabilities come from the selected session, never invented transport flags. */
data class MusicState(
    val title: String = "", val artist: String = "", val position: Long = 0,
    val duration: Long = 0, val state: Int = PlaybackState.STATE_NONE,
    val actions: Long = 0, val available: Boolean = false
) {
    val playing: Boolean get() = state == PlaybackState.STATE_PLAYING
    fun allows(action: String): Boolean {
        val flag = when (action) {
            "previous" -> PlaybackState.ACTION_SKIP_TO_PREVIOUS
            "next" -> PlaybackState.ACTION_SKIP_TO_NEXT
            "pause" -> PlaybackState.ACTION_PAUSE or PlaybackState.ACTION_PLAY_PAUSE
            "toggle" -> (if (playing) PlaybackState.ACTION_PAUSE else PlaybackState.ACTION_PLAY) or PlaybackState.ACTION_PLAY_PAUSE
            else -> 0L
        }
        return available && flag != 0L && actions and flag != 0L
    }
    fun media(): Map<String, Any?> = mapOf(
        "available" to available, "playing" to playing, "title" to title, "artist" to artist,
        "position" to position / 1000.0, "duration" to duration / 1000.0,
        "timeline_available" to (available && duration > 0),
        "can_toggle" to allows("toggle"), "can_previous" to allows("previous"), "can_next" to allows("next"),
        "external" to true, "att_available" to false)
}
