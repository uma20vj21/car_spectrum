package jp.cardsp.lab.car_spectrum

import android.os.Build
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Test
import org.junit.runner.RunWith

/** Native ABI compatibility only. Does not authenticate, request tokens, or play music. */
@RunWith(AndroidJUnit4::class)
class MusicKitProbe {
    @Test fun loadPublicSdkLibrary() {
        check(InstrumentationRegistry.getInstrumentation().targetContext.packageName.endsWith(".fixture"))
        val result = JSONObject().put("device_abis", Build.SUPPORTED_ABIS.joinToString(","))
        try {
            System.loadLibrary("c++_shared")
            System.loadLibrary("appleMusicSDK")
            Class.forName("com.apple.android.music.playback.controller.MediaPlayerControllerFactory")
            result.put("native_load", true)
        } catch (failure: LinkageError) {
            result.put("native_load", false).put("error_type", failure.javaClass.simpleName)
        } catch (failure: Exception) {
            result.put("native_load", false).put("error_type", failure.javaClass.simpleName)
        }
        println("MUSICKIT_SDK_PROBE $result")
    }
}
