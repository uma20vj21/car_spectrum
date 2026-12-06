package jp.cardsp.lab.car_spectrum

import android.media.session.PlaybackState
import org.junit.Assert.*
import org.junit.Test

class MusicStateTest {
    @Test fun capabilitiesFollowTheActualPlayerAndDisappearWithTheSession() {
        val current = MusicState(title="Track", duration=90000, state=PlaybackState.STATE_PLAYING,
            actions=PlaybackState.ACTION_PAUSE or PlaybackState.ACTION_SKIP_TO_NEXT, available=true)
        assertTrue(current.allows("toggle"))
        assertTrue(current.allows("next"))
        assertFalse(current.allows("previous"))
        assertEquals(90.0, current.media()["duration"])
        assertFalse(current.copy(available=false).allows("toggle"))
        assertFalse(current.copy(state=PlaybackState.STATE_PAUSED).allows("toggle"))
        assertTrue(current.copy(state=PlaybackState.STATE_PAUSED, actions=PlaybackState.ACTION_PLAY).allows("toggle"))
    }
}
