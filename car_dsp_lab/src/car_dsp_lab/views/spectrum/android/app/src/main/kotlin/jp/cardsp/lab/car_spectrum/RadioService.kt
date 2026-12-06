package jp.cardsp.lab.car_spectrum

import androidx.media3.common.util.UnstableApi
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSessionService
import androidx.media3.session.DefaultMediaNotificationProvider
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.os.Build

@UnstableApi
class RadioService : MediaSessionService() {
    private var session: MediaSession? = null
    override fun onCreate() {
        super.onCreate()
        setMediaNotificationProvider(DefaultMediaNotificationProvider.Builder(this).setNotificationId(101).build())
        if (Build.VERSION.SDK_INT >= 26) {
            val manager = getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(NotificationChannel("radio_start", "音楽・ラジオ再生", NotificationManager.IMPORTANCE_LOW))
            val notification = Notification.Builder(this, "radio_start")
                .setContentTitle("CAR DSP LAB").setContentText("音声を準備しています")
                .setSmallIcon(android.R.drawable.ic_media_play).setOngoing(true).build()
            startForeground(101, notification)
        }
        val activity = PendingIntent.getActivity(this, 0,
            Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        session = MediaSession.Builder(this, RadioEngine.get(this).player).setSessionActivity(activity).build()
        addSession(session!!)
    }
    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaSession? = session
    override fun onDestroy() {
        session?.release()
        session = null
        super.onDestroy()
    }
}
