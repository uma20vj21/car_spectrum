package jp.cardsp.lab.car_spectrum

import android.content.Context
import android.content.Intent
import android.content.pm.ShortcutInfo
import android.content.pm.ShortcutManager
import android.graphics.drawable.Icon
import android.os.Build

/** A persistent launcher entry, without keeping a background process alive. */
class HomeShortcut(private val context: Context) {
    private val id = "car_dsp_home"
    fun supported(): Boolean = Build.VERSION.SDK_INT >= 26 &&
        context.getSystemService(ShortcutManager::class.java).isRequestPinShortcutSupported
    fun pinned(): Boolean = Build.VERSION.SDK_INT >= 26 &&
        context.getSystemService(ShortcutManager::class.java).pinnedShortcuts.any { it.id == id }
    fun launchIntent(): Intent = Intent(context, MainActivity::class.java)
        .setAction(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
    fun request(): Boolean {
        if (pinned()) return true
        if (!supported()) return false
        val shortcut = ShortcutInfo.Builder(context, id).setShortLabel("CAR DSP LAB")
            .setLongLabel("CAR DSP LAB · スペアナ / DSP")
            .setIcon(Icon.createWithResource(context, R.drawable.ic_receiver))
            .setIntent(launchIntent()).build()
        return context.getSystemService(ShortcutManager::class.java).requestPinShortcut(shortcut, null)
    }
    fun status() = mapOf("supported" to supported(), "pinned" to pinned())
}
