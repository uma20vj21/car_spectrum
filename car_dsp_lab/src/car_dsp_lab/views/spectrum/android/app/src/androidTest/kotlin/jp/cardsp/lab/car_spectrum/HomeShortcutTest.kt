package jp.cardsp.lab.car_spectrum

import android.content.Intent
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class HomeShortcutTest {
    @Test fun shortcutTargetsTheInstalledNativeAppWithoutWebNavigation() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val intent = HomeShortcut(context).launchIntent()
        assertEquals(context.packageName, intent.component?.packageName)
        assertEquals(Intent.ACTION_MAIN, intent.action)
        assertTrue(intent.hasCategory(Intent.CATEGORY_LAUNCHER))
        assertNull(intent.data)
    }
}
