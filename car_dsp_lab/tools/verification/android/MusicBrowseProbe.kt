package jp.cardsp.lab.car_spectrum

import android.content.ComponentName
import android.media.browse.MediaBrowser
import android.os.Bundle
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** Opt-in read-only compatibility probe; never plays a track or logs library titles. */
@RunWith(AndroidJUnit4::class)
class MusicBrowseProbe {
    @Test fun installedServices() {
        val ins = InstrumentationRegistry.getInstrumentation()
        val context = ins.targetContext
        check(context.packageName.endsWith(".fixture"))
        for ((pkg, service) in listOf(
            "com.apple.android.music" to "com.apple.android.music.player.MediaPlaybackService",
            "com.spotify.music" to "com.spotify.mediabrowserservice.mediabrowserservice.SpotifyMediaBrowserService",
            "com.spotify.music" to "com.spotify.mediabrowserservice.medialibraryservice.SpotifyMediaLibraryService"
        )) {
            val done = CountDownLatch(1)
            val report = JSONObject().put("package", pkg).put("service", service)
            lateinit var browser: MediaBrowser
            ins.runOnMainSync {
                browser = MediaBrowser(context, ComponentName(pkg, service), object : MediaBrowser.ConnectionCallback() {
                    override fun onConnected() {
                        report.put("connected", true)
                        browser.subscribe(browser.root, object : MediaBrowser.SubscriptionCallback() {
                            override fun onChildrenLoaded(parentId: String, children: MutableList<MediaBrowser.MediaItem>) {
                                report.put("children", children.size)
                                report.put("browsable", children.count { it.isBrowsable })
                                report.put("playable", children.count { it.isPlayable })
                                done.countDown()
                            }
                            override fun onError(parentId: String) { report.put("browse_error", true); done.countDown() }
                        })
                    }
                    override fun onConnectionFailed() { report.put("connected", false); done.countDown() }
                    override fun onConnectionSuspended() { report.put("suspended", true); done.countDown() }
                }, Bundle())
                try { browser.connect() } catch (e: RuntimeException) {
                    report.put("error_type", e.javaClass.simpleName); done.countDown()
                }
            }
            if (!done.await(15, TimeUnit.SECONDS)) report.put("timeout", true)
            ins.runOnMainSync { browser.disconnect() }
            println("MUSIC_BROWSE_PROBE $report")
        }
    }
}
