package jp.cardsp.lab.car_spectrum

import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import androidx.media3.common.util.UnstableApi

/** Required identity for MediaSessionManager access. Notification contents are unused. */
@UnstableApi
class MusicListener : NotificationListenerService() {
    override fun onListenerConnected() { RadioEngine.get(applicationContext).refreshMusic() }
    override fun onListenerDisconnected() { RadioEngine.get(applicationContext).refreshMusic() }
    override fun onNotificationPosted(notification: StatusBarNotification) {
        if (notification.packageName in MusicRemote.TARGETS.values) RadioEngine.get(applicationContext).refreshMusic()
    }
}
