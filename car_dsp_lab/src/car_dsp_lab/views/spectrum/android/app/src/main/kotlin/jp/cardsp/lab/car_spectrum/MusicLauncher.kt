package jp.cardsp.lab.car_spectrum

import android.content.Context
import android.content.Intent
import android.net.Uri

/** Launch the installed native app, without sending music.apple.com URLs to it.
 * Some app versions forward web links back to the browser. Track selection stays
 * in the native app's own search/library UI. Only installation uses a store URL. */
class MusicLauncher(private val context: Context,
    private val targets: Map<String, String> = MusicRemote.TARGETS) {
    fun installed(provider: String?): Boolean = targets[provider]?.let {
        context.packageManager.getLaunchIntentForPackage(it) != null
    } == true

    fun intent(provider: String?, section: String = "home"): Intent {
        val target = targets[provider] ?: throw IllegalArgumentException("音楽サービスを選択してください")
        require(section in listOf("home", "search", "library")) { "開く画面が不正です" }
        val native = context.packageManager.getLaunchIntentForPackage(target)
        if (native != null) return native.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val store = Intent(Intent.ACTION_VIEW,
            Uri.parse("https://play.google.com/store/apps/details?id=$target"))
            .setPackage("com.android.vending")
        if (store.resolveActivity(context.packageManager) == null) store.setPackage(null)
        require(store.resolveActivity(context.packageManager) != null) { "Google Playを開けません。公式アプリを導入してください" }
        return store.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }
    fun open(provider: String?, section: String = "home") {
        context.startActivity(intent(provider, section))
    }
}
