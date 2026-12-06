package jp.cardsp.lab.car_spectrum

import android.content.Intent
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class MusicLauncherTest {
    @Test fun installedAppUsesItsNativeLauncherForEveryMusicEntry() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val launch = MusicLauncher(context, mapOf("apple" to context.packageName))
        assertTrue(launch.installed("apple"))
        for (section in listOf("home", "search", "library")) {
            val intent = launch.intent("apple", section)
            assertEquals(Intent.ACTION_MAIN, intent.action)
            assertNull(intent.data) // Never a music.apple.com URL.
            assertEquals(context.packageName, intent.component?.packageName)
            assertTrue(intent.flags and Intent.FLAG_ACTIVITY_NEW_TASK != 0)
        }
    }
    @Test fun absentAppOpensItsOwnGooglePlayListingAndRejectsUnknownTargets() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val missing = "jp.cardsp.test.not_installed"
        val launch = MusicLauncher(context, mapOf("spotify" to missing))
        assertFalse(launch.installed("spotify"))
        val handler = Intent(Intent.ACTION_VIEW,android.net.Uri.parse("https://play.google.com/store/apps/details?id=$missing"))
        if (handler.resolveActivity(context.packageManager) == null) {
            // Google APIs AVDs can have neither Play Store nor a browser. This
            // is a real supported error path, rather than an OS incompatibility.
            try { launch.intent("spotify"); fail("No store/browser") }
            catch (error: IllegalArgumentException) { assertTrue(error.message!!.contains("Google Play")) }
        } else {
            val intent = launch.intent("spotify")
            assertEquals("play.google.com", intent.data?.host)
            assertEquals(missing, intent.data?.getQueryParameter("id"))
            if (context.packageManager.getLaunchIntentForPackage("com.android.vending") != null)
                assertEquals("com.android.vending", intent.`package`)
        }
        try { launch.intent("unknown"); fail("Unknown provider") } catch (_: IllegalArgumentException) { }
        try { launch.intent("spotify", "https://example.com"); fail("Unknown section") } catch (_: IllegalArgumentException) { }
    }
}
