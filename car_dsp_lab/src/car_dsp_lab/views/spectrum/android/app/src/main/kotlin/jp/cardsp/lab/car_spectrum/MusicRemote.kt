package jp.cardsp.lab.car_spectrum

import android.app.NotificationManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.media.MediaMetadata
import android.media.session.MediaController
import android.media.session.MediaSessionManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings

/** Official apps own audio, authentication and background playback.
 * This bridge observes only the selected, allowlisted music MediaSession.
 * It does not read notification text or copy protected audio into our DSP. */
class MusicRemote(
    private val context: Context,
    private val changed: () -> Unit,
    private val targets: Map<String, String> = TARGETS,
    private val sessionsForTest: (() -> List<MediaController>)? = null
) {
    companion object {
        val TARGETS = mapOf("apple" to "com.apple.android.music", "spotify" to "com.spotify.music")
    }
    private val handler = Handler(Looper.getMainLooper())
    private val manager = context.getSystemService(Context.MEDIA_SESSION_SERVICE) as MediaSessionManager
    private val listener = ComponentName(context, MusicListener::class.java)
    private val launcher = MusicLauncher(context, targets)
    private var controller: MediaController? = null
    private var watching = false
    var provider: String? = null; private set
    var followPlaying = false; private set
    private var manualUntil = 0L
    fun setFollow(value: Boolean) { followPlaying = value; manualUntil = 0; refresh(); changed() }
    val selected: Boolean get() = provider != null
    private val activeListener = MediaSessionManager.OnActiveSessionsChangedListener { refresh(); changed() }
    private val callback = object : MediaController.Callback() {
        override fun onPlaybackStateChanged(state: android.media.session.PlaybackState?) { changed() }
        override fun onMetadataChanged(metadata: MediaMetadata?) { changed() }
        override fun onSessionDestroyed() { bind(null); refresh(); changed() }
    }
    fun hasAccess(): Boolean {
        if (sessionsForTest != null) return true
        if (Build.VERSION.SDK_INT >= 27)
            return (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager)
                .isNotificationListenerAccessGranted(listener)
        return Settings.Secure.getString(context.contentResolver, "enabled_notification_listeners")
            ?.split(':')?.any { ComponentName.unflattenFromString(it) == listener } == true
    }
    fun installed(): Boolean = launcher.installed(provider)
    fun select(value: String?) {
        require(value == null || targets.containsKey(value)) { "Apple MusicまたはSpotifyを選択してください" }
        if (provider != value) { pause(); bind(null) }
        provider = value
        manualUntil = SystemClock.elapsedRealtime() + 2000
        refresh()
        changed()
    }
    private fun bind(value: MediaController?) {
        if (value?.sessionToken == controller?.sessionToken) return
        controller?.unregisterCallback(callback)
        controller = value
        value?.registerCallback(callback, handler)
    }
    fun refresh() {
        if (!selected || !hasAccess()) { unwatch(); bind(null); return }
        try {
            if (!watching && sessionsForTest == null) {
                manager.addOnActiveSessionsChangedListener(activeListener, listener, handler)
                watching = true
            }
            val sessions = sessionsForTest?.invoke() ?: manager.getActiveSessions(listener)
            if (followPlaying && SystemClock.elapsedRealtime() >= manualUntil &&
                controller?.playbackState?.state != android.media.session.PlaybackState.STATE_PLAYING) {
                val playing = sessions.firstOrNull { it.packageName in targets.values && it.playbackState?.state == android.media.session.PlaybackState.STATE_PLAYING }
                val next = targets.entries.firstOrNull { it.value == playing?.packageName }?.key
                if (next != null && next != provider) { bind(null); provider = next }
            }
            val candidates = sessions.filter { it.packageName == targets[provider] }
            bind(candidates.maxByOrNull { if (it.playbackState?.state == android.media.session.PlaybackState.STATE_PLAYING) 1 else 0 })
        } catch (_: SecurityException) { unwatch(); bind(null) }
    }
    private fun unwatch() {
        if (watching) manager.removeOnActiveSessionsChangedListener(activeListener)
        watching = false
    }
    fun snapshot(): MusicState {
        val c = controller ?: return MusicState()
        val playback = c.playbackState
        val metadata = c.metadata
        val duration = metadata?.getLong(MediaMetadata.METADATA_KEY_DURATION) ?: 0
        var position = (playback?.position ?: 0).coerceAtLeast(0)
        if (playback?.state == android.media.session.PlaybackState.STATE_PLAYING && playback.lastPositionUpdateTime > 0)
            position += ((SystemClock.elapsedRealtime() - playback.lastPositionUpdateTime).coerceAtLeast(0) * playback.playbackSpeed).toLong()
        if (duration > 0) position = position.coerceAtMost(duration)
        return MusicState(
            metadata?.getString(MediaMetadata.METADATA_KEY_TITLE) ?: metadata?.getString(MediaMetadata.METADATA_KEY_DISPLAY_TITLE) ?: "",
            metadata?.getString(MediaMetadata.METADATA_KEY_ARTIST) ?: "", position, duration,
            playback?.state ?: android.media.session.PlaybackState.STATE_NONE, playback?.actions ?: 0,
            playback != null)
    }
    fun status(): Map<String, Any?> = mapOf("provider" to provider, "installed" to installed(),
        "access" to hasAccess(), "session_available" to snapshot().available,
        "mode" to "official_app", "dsp_supported" to false, "follow_playing" to followPlaying)
    fun control(action: String) {
        refresh()
        val current = snapshot()
        require(current.allows(action)) { "公式アプリで再生を開始するか、通知へのアクセスを確認してください" }
        val controls = controller!!.transportControls
        when (action) {
            "previous" -> controls.skipToPrevious()
            "next" -> controls.skipToNext()
            "pause" -> controls.pause()
            "toggle" -> if (current.playing) controls.pause() else controls.play()
        }
    }
    fun pause() {
        if (snapshot().playing && snapshot().allows("pause")) controller?.transportControls?.pause()
    }
    fun openApp(section: String = "home") {
        launcher.open(provider, section)
    }
    fun openPermission() {
        val intent = Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)
        context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
    fun close() { unwatch(); bind(null) }
}
