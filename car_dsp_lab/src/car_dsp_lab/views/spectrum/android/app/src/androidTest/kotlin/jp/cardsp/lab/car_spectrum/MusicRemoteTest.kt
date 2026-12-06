package jp.cardsp.lab.car_spectrum

import android.media.MediaMetadata
import android.media.session.MediaSession
import android.media.session.PlaybackState
import android.os.Handler
import android.os.Looper
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

/** Real Android MediaSession/Controller contracts with an owned fixture session.
 * No notification permission is granted and no Apple/Spotify account is mocked. */
@RunWith(AndroidJUnit4::class)
class MusicRemoteTest {
    @Test fun automaticFollowingUsesPlayingSessionButNeverLeavesRadio() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val session = MediaSession(context, "owned_follow_contract")
        session.setMetadata(metadata("FOLLOW TEST TRACK"))
        session.setPlaybackState(playback(PlaybackState.STATE_PLAYING))
        session.isActive = true
        val remote = MusicRemote(context, {}, mapOf("apple" to "other.package", "spotify" to context.packageName), { listOf(session.controller) })
        try {
            remote.select("apple")
            assertFalse(remote.snapshot().available)
            remote.setFollow(true)
            assertEquals("spotify", remote.provider)
            assertEquals("FOLLOW TEST TRACK", remote.snapshot().title)
            remote.select(null) // Radio owns the source.
            remote.refresh()
            assertNull(remote.provider)
        } finally { remote.close(); session.release() }
    }
    private fun metadata(title: String) = MediaMetadata.Builder()
        .putString(MediaMetadata.METADATA_KEY_TITLE, title)
        .putString(MediaMetadata.METADATA_KEY_ARTIST, "TEST ONLY")
        .putLong(MediaMetadata.METADATA_KEY_DURATION, 60000).build()
    private fun playback(state: Int) = PlaybackState.Builder()
        .setActions(PlaybackState.ACTION_PLAY or PlaybackState.ACTION_PAUSE or PlaybackState.ACTION_SKIP_TO_NEXT)
        .setState(state, 1000, 1f).build()

    @Test fun selectedSessionReportsMetadataAndReceivesPausePlayNext() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val session = MediaSession(context, "owned_music_contract")
        val pause = CountDownLatch(1); val play = CountDownLatch(1); val next = CountDownLatch(1)
        session.setCallback(object : MediaSession.Callback() {
            override fun onPause() { session.setPlaybackState(playback(PlaybackState.STATE_PAUSED)); pause.countDown() }
            override fun onPlay() { session.setPlaybackState(playback(PlaybackState.STATE_PLAYING)); play.countDown() }
            override fun onSkipToNext() { session.setMetadata(metadata("SECOND TEST TRACK")); next.countDown() }
        }, Handler(Looper.getMainLooper()))
        session.setMetadata(metadata("FIRST TEST TRACK"))
        session.setPlaybackState(playback(PlaybackState.STATE_PLAYING))
        session.isActive = true
        val remote = MusicRemote(context, {}, mapOf("apple" to context.packageName), { listOf(session.controller) })
        try {
            remote.select("apple")
            assertEquals("FIRST TEST TRACK", remote.snapshot().title)
            assertEquals("TEST ONLY", remote.snapshot().artist)
            assertTrue(remote.snapshot().allows("toggle"))
            assertFalse(remote.snapshot().allows("previous"))
            remote.control("toggle"); assertTrue(pause.await(3, TimeUnit.SECONDS))
            assertFalse(remote.snapshot().playing)
            remote.control("toggle"); assertTrue(play.await(3, TimeUnit.SECONDS))
            remote.control("next"); assertTrue(next.await(3, TimeUnit.SECONDS))
            assertEquals("SECOND TEST TRACK", remote.snapshot().title)
        } finally { remote.close(); session.release() }
    }
    @Test fun wrongProviderAndRevokedAccessCannotControlAnOldSession() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val session = MediaSession(context, "owned_selection_contract")
        val next = AtomicInteger()
        session.setCallback(object : MediaSession.Callback() { override fun onSkipToNext() { next.incrementAndGet() } }, Handler(Looper.getMainLooper()))
        session.setPlaybackState(playback(PlaybackState.STATE_PAUSED))
        session.isActive = true
        var revoked = false
        val remote = MusicRemote(context, {}, mapOf("apple" to context.packageName, "spotify" to "other.package"),
            { if (revoked) throw SecurityException("test revocation") else listOf(session.controller) })
        try {
            remote.select("spotify"); assertFalse(remote.snapshot().available)
            remote.select("apple"); assertTrue(remote.snapshot().available)
            revoked = true; remote.refresh(); assertFalse(remote.snapshot().available)
            try { remote.control("next"); fail("Revoked session must reject control") } catch (_: IllegalArgumentException) { }
            assertEquals(0, next.get())
        } finally { remote.close(); session.release() }
    }
}
