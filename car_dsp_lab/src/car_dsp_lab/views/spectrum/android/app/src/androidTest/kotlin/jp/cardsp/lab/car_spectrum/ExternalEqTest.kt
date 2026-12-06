package jp.cardsp.lab.car_spectrum

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.os.Build
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

/** Own AudioTrack session: verifies real OS effect attachment, without capturing
 * protected playback, microphone permission or external account credentials. */
@RunWith(AndroidJUnit4::class)
class ExternalEqTest {
    @Test fun attachesOnlyAnAllowedAnnouncedSessionAndReleasesOnClose() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val track = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).build())
            .setAudioFormat(AudioFormat.Builder().setSampleRate(48000).setChannelMask(AudioFormat.CHANNEL_OUT_STEREO)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
            .setBufferSizeInBytes(19200).build()
        val eq = ExternalEq(context, {}, mapOf("apple" to context.packageName))
        val id = track.audioSessionId
        assertTrue(id > 0)
        try {
            eq.configure(doubleArrayOf(6.0, 3.0, 0.0, -3.0, -1.5, 0.0, 1.5, 3.0, 6.0))
            eq.setEnabled(true)
            eq.synchronize("apple", true)
            eq.announce("unrelated.package", id, true)
            eq.announce(context.packageName, 0, true)
            assertFalse(eq.connected())
            eq.announce(context.packageName, id, true)
            assertTrue("OS EQ attachment: ${eq.status()}", eq.connected())
            assertEquals(id, eq.status()["session"])
            if (Build.VERSION.SDK_INT >= 28 && eq.status()["bands"] == 9) {
                // A second DynamicsProcessing constructor would reset the chain,
                // even with a null Config. Read the existing effect instance.
                assertEquals(6f, eq.appliedGains()[0], .01f)
                assertEquals(-3f, eq.appliedGains()[3], .01f)
                assertTrue(eq.stagesEnabled())
            }
            eq.announce(context.packageName, id + 1, false)
            assertTrue(eq.connected()) // A stale close must not detach current audio.
            eq.synchronize("apple", false)
            assertFalse(eq.connected())
            eq.synchronize("apple", true)
            assertTrue(eq.connected())
            eq.announce(context.packageName, id, false)
            assertFalse(eq.connected())
            assertEquals(0, eq.status()["session"])
        } finally { eq.close(); track.release() }
    }
}
