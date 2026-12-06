package jp.cardsp.lab.car_spectrum

import android.content.Context
import android.content.Intent
import android.media.AudioManager
import android.net.Uri
import android.os.Handler
import android.os.Looper
import androidx.core.content.ContextCompat
import androidx.media3.common.*
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.okhttp.OkHttpDataSource
import androidx.media3.exoplayer.DefaultRenderersFactory
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.audio.AudioSink
import androidx.media3.exoplayer.audio.DefaultAudioSink
import androidx.media3.exoplayer.hls.HlsMediaSource
import androidx.media3.exoplayer.source.ProgressiveMediaSource
import okhttp3.OkHttpClient
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

@UnstableApi
class RadioEngine private constructor(private val context: Context) {
    companion object {
        private var instance: RadioEngine? = null
        fun get(context: Context): RadioEngine = instance ?: RadioEngine(context.applicationContext).also { instance = it }
    }
    private val main = Handler(Looper.getMainLooper())
    private val workers = Executors.newSingleThreadExecutor()
    private val client = OkHttpClient.Builder().connectTimeout(10, TimeUnit.SECONDS).readTimeout(15, TimeUnit.SECONDS).build()
    val model = LabState(context)
    val library = AudioLibrary(context)
    private var libraryMode = false
    private val home = HomeShortcut(context)
    private val appVersion = context.packageManager.getPackageInfo(context.packageName, 0).versionName ?: ""
    val dsp = PcmProcessor()
    val systemDsp = SystemDsp(context)
    private var systemServiceStarted = false
    val music = MusicRemote(context, { syncExternal(); publish() })
    val externalEq = ExternalEq(context, { publish() })
    val outputDsp = OutputDsp()
    val externalSpectrum = ExternalSpectrum(context)
    private val keySound = KeySound()
    var uiVisible = false
        set(value) { field = value; syncSpectrum(); if (!value) keySound.close() }
    val player = ExoPlayer.Builder(context, object : DefaultRenderersFactory(context) {
        override fun buildAudioSink(context: Context, enableFloatOutput: Boolean, enableAudioOutputPlaybackParams: Boolean): AudioSink =
            DefaultAudioSink.Builder(context).setEnableFloatOutput(false).setAudioProcessors(arrayOf(dsp)).build()
    }).setLoadControl(DefaultLoadControl.Builder().setBufferDurationsMs(5000, 20000, 1000, 1500).build()).build()
    private val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private var generation = 0
    private var station: Map<*, *>? = null
    private var radioStatus = "stopped"
    private var error: String? = null
    private var levelSource = ""
    private var levelTrack = ""
    var events: ((Map<String, Any?>) -> Unit)? = null
    init {
        externalEq.start()
        music.setFollow(model.users.optBoolean("music_follow", false))
        player.trackSelectionParameters = player.trackSelectionParameters.buildUpon()
            .setAudioOffloadPreferences(TrackSelectionParameters.AudioOffloadPreferences.Builder()
                .setAudioOffloadMode(TrackSelectionParameters.AudioOffloadPreferences.AUDIO_OFFLOAD_MODE_DISABLED).build()).build()
        player.setAudioAttributes(AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MUSIC).build(), true)
        player.setHandleAudioBecomingNoisy(true)
        player.setWakeMode(C.WAKE_MODE_NETWORK)
        player.addListener(object : Player.Listener {
            override fun onPlaybackStateChanged(state: Int) {
                if (station != null) radioStatus = when (state) {
                    Player.STATE_BUFFERING -> "buffering"
                    Player.STATE_READY -> if (player.playWhenReady) "playing" else "stopped"
                    Player.STATE_ENDED -> "error"
                    else -> radioStatus
                }
                publish()
            }
            override fun onIsPlayingChanged(isPlaying: Boolean) {
                if (station != null && player.playbackState == Player.STATE_READY)
                    radioStatus = if (isPlaying) "playing" else if (player.playWhenReady) "buffering" else "stopped"
                publish()
            }
            override fun onPlayerError(failure: PlaybackException) {
                radioStatus = if (libraryMode) "stopped" else "error"
                error = if (libraryMode) "音声ファイルを再生できません。ファイルの権限・形式を確認してください" else "配信音声を再生できません。再接続か別の局を選択してください"
                publish()
            }
            override fun onMediaItemTransition(mediaItem: MediaItem?, reason: Int) { updateDsp(); publish() }
        })
        updateDsp()
        main.post(object : Runnable {
            override fun run() {
                if (uiVisible) events?.invoke(mapOf("event" to "spectrum", "levels" to
                    if (systemDsp.connected()) systemDsp.snapshot()["levels"] ?: List(18) { 0.0 }
                    else if (music.selected) externalSpectrum.levels else if (player.isPlaying) dsp.levels else List(18) { 0.0 }))
                if ((uiVisible || systemServiceStarted) && (music.selected || libraryMode || systemDsp.installed) && System.currentTimeMillis() - lastMusicRefresh > 1000) {
                    lastMusicRefresh = System.currentTimeMillis()
                    refreshMusic()
                }
                // The external player bypasses ExoPlayer; keep numeric route /
                // gain diagnostics fresh there as well, including in background.
                if (System.currentTimeMillis() - lastDiagnostic > 5000 &&
                    (player.isPlaying || (music.selected && systemDsp.connected() && audio.isMusicActive))) saveDiagnostics()
                val step = model.display.optInt("spectrum_response", 4)
                val interval = when (step) { 1 -> 50L; 2 -> 42L; 5 -> 17L; else -> 33L }
                main.postDelayed(this, if (uiVisible) interval else 500L)
            }
        })
    }
    private var lastDiagnostic = 0L
    private var lastMusicRefresh = 0L
    fun refreshMusic() { music.refresh(); syncExternal(); syncSpectrum(); publish() }
    private fun syncSpectrum() {
        externalSpectrum.synchronize(model.users.optBoolean("external_spectrum", false) && music.selected && !systemDsp.connected(), uiVisible)
    }
    private fun syncExternal() {
        val base = if (music.selected) "app:${music.provider}" else if (libraryMode) "local" else if (station != null) "radio:${station?.get("id")}" else "idle"
        val track = if (music.selected) music.snapshot().let { if (it.title.isEmpty()) "" else "${it.title}\n${it.artist}" }
            else if (libraryMode) player.currentMediaItem?.mediaId.orEmpty() else ""
        if (base != levelSource || (track.isNotEmpty() && levelTrack.isNotEmpty() && track != levelTrack)) {
            systemDsp.sourceChanged(); dsp.resetLoudness()
        }
        if (base != levelSource) levelTrack=""
        levelSource=base
        if (track.isNotEmpty()) levelTrack=track
        systemDsp.synchronize(model.users.optBoolean("system_dsp", true), DspParameters.config(model.settings, model.preset(), model.enabled, model.attenuated))
        if (systemDsp.connected() && !systemServiceStarted) {
            try {
                ContextCompat.startForegroundService(context, Intent(context, SystemDspService::class.java))
                systemServiceStarted = true
            } catch (_: RuntimeException) { systemDsp.suspend("アプリを開き直して共通DSPを開始してください") }
        } else if (!systemDsp.connected() && systemServiceStarted) {
            context.stopService(Intent(context, SystemDspService::class.java)); systemServiceStarted = false
        }
        dsp.systemBypass = systemDsp.connected()
        val route = dspRoute()
        val wholeOutput = route.compatibilityAllowed
        externalEq.setEnabled(route.sessionEqAllowed)
        outputDsp.synchronize(wholeOutput, music.selected && music.hasAccess() && music.snapshot().playing,
            model.settings, model.preset(), model.enabled, model.attenuated)
        externalEq.synchronize(music.provider, music.selected && music.hasAccess() && music.snapshot().available)
    }
    private fun dspRoute() = DspRoute(model.users.optBoolean("system_dsp", true), systemDsp.connected(),
        model.users.optBoolean("external_dsp", false), model.users.optBoolean("external_eq", false))
    private fun saveDiagnostics(): Map<String, Any?> {
        lastDiagnostic = System.currentTimeMillis()
        // External decoder formats are not observable here. Do not label an
        // external source with the preceding radio decoder's stale format.
        val format = if (music.selected) null else player.audioFormat
        val current = state()
        val shared = current["system_dsp"] as Map<*, *>
        val levels = if (systemDsp.connected()) shared["levels"] else if (music.selected) externalSpectrum.levels else dsp.levels
        val report = current + mapOf("captured_at_ms" to lastDiagnostic, "process_id" to android.os.Process.myPid(),
            "pcm" to dsp.diagnostics(), "levels" to levels,
            "audio_format" to mapOf("mime" to format?.sampleMimeType, "rate" to format?.sampleRate, "channels" to format?.channelCount))
        val directory = java.io.File(context.filesDir, "logs").also { it.mkdirs() }
        java.io.File(directory, "audio_diagnostics.json").writeText(JSONObject(report).toString(2))
        return report
    }
    private fun updateDsp() {
        dsp.configure(model.settings, model.preset(), model.enabled, model.attenuated)
        externalEq.configure(DoubleArray(9) { model.settings.getJSONArray("eq_gains").getDouble(it) })
        syncExternal()
        syncSpectrum()
    }
    private fun media(): Map<String, Any?> {
        val output = mapOf("volume_available" to true,
            "volume" to audio.getStreamVolume(AudioManager.STREAM_MUSIC).toDouble() / audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC))
        if (music.selected) return music.snapshot().media() + output + mapOf(
            "att" to ((systemDsp.connected() || outputDsp.connected()) && model.attenuated), "att_available" to (systemDsp.connected() || outputDsp.connected()))
        if (libraryMode) return mapOf("available" to (player.mediaItemCount > 0), "playing" to player.isPlaying,
            "title" to (player.mediaMetadata.title?.toString() ?: "MUSIC LIBRARY"),
            "artist" to (player.mediaMetadata.artist?.toString() ?: ""),
            "position" to player.currentPosition.coerceAtLeast(0).toDouble() / 1000,
            "duration" to player.duration.takeIf { it > 0 }?.toDouble()?.div(1000),
            "timeline_available" to (player.duration > 0), "can_toggle" to (player.mediaItemCount > 0),
            "can_previous" to player.hasPreviousMediaItem(), "can_next" to player.hasNextMediaItem(),
            "att" to model.attenuated, "att_available" to true) + output
        return mapOf("available" to player.isPlaying, "playing" to player.isPlaying,
            "title" to (station?.get("name") ?: "ANDROID AUDIO"), "artist" to "", "timeline_available" to false,
            "can_toggle" to false, "can_previous" to false, "can_next" to false,
            "att" to model.attenuated, "att_available" to true) + output
    }
    fun state(): Map<String, Any?> {
        val shared = systemDsp.snapshot()
        val path = dspRoute().mode(music.selected)
        val routeWarning = shared["route_unconfirmed"] == true
        return mapOf(
        "settings" to codec(model.settings), "display" to codec(model.display), "user_settings" to codec(model.users),
        "dsp_enabled" to (model.enabled && (!music.selected || systemDsp.connected() || outputDsp.connected())),
        "effects_available" to (!music.selected || systemDsp.connected() || outputDsp.connected()),
        "eq_available" to (!music.selected || systemDsp.connected() || externalEq.enabled || outputDsp.connected()),
        "eq_active" to ((!music.selected || systemDsp.connected() || externalEq.connected() || outputDsp.connected()) && (0 until 9).any { model.settings.getJSONArray("eq_gains").getDouble(it) != 0.0 }),
        "display_notice" to codec(model.notice), "source" to "pc", "source_name" to "Android再生音",
        "system_dsp" to shared,
        "audio_path" to mapOf("mode" to path, "same_kernel" to (path == "shared_pcm" && !routeWarning),
            "processing" to (shared["processing"] == true), "source" to (music.provider ?: if (libraryMode) "local" else "radio"),
            "app_pcm_bypassed" to dsp.systemBypass, "compatibility_active" to outputDsp.connected()),
        "library" to (library.snapshot() + mapOf("current_id" to if (libraryMode) player.currentMediaItem?.mediaId else null)),
        "media" to media(), "music" to (music.status() + (if (libraryMode) mapOf("provider" to "local", "mode" to "in_app_pcm", "dsp_supported" to true) else mapOf("dsp_supported" to (systemDsp.connected() || outputDsp.connected()))) + mapOf("external_eq" to externalEq.status(),
            "external_spectrum" to externalSpectrum.status(), "external_dsp" to outputDsp.status())),
        "radio" to mapOf("status" to radioStatus, "playing" to (!libraryMode && player.isPlaying), "error" to if (libraryMode) null else error, "id" to station?.get("id"), "band" to station?.get("band")),
        "pc_active" to (player.isPlaying || music.snapshot().playing || (music.selected && shared["processing"] == true && audio.isMusicActive)), "connected" to (player.isPlaying || systemDsp.connected() || outputDsp.connected()),
        "configuration_applied" to (path != "shared_unavailable" && !routeWarning),
        "busy" to false, "reference" to false, "exporting" to false, "file_loaded" to false,
        "status" to (error ?: if (systemDsp.connected()) shared["message"] else if (path == "shared_unavailable") "FM/AMと同じDSPは未適用：共通DSPへの接続が必要です" else if (libraryMode) "アプリ内音楽：FM/AMと同じ独自DSP" else if (music.selected) if (outputDsp.connected()) "公式アプリ連携：外部DSP適用中（Android音場近似）" else "公式アプリ連携：ソースから外部DSPを設定できます" else if (player.isPlaying) "ライブ受信中" else "SRCからネットラジオを選択してください"),
        "output_name" to "Androidのメディア出力", "sample_rate" to dsp.rate, "setup_required" to false,
        "registering" to false, "error" to error, "platform" to "android", "app_version" to appVersion,
        "home_shortcut" to home.status(), "button_sound" to keySound.status())
    }
    fun publish() { events?.invoke(mapOf("event" to "state", "state" to state())) }
    fun command(method: String, params: Map<*, *>): Map<String, Any?> {
        if (method == "key_sound") {
            keySound.play(model.users.optBoolean("key_sounds", true), systemDsp.connected() || outputDsp.connected(), model.users.optString("key_sound_level", "Mid"))
            return mapOf("state" to state())
        }
        when (method) {
            "connect" -> return mapOf("root" to context.filesDir.absolutePath, "catalog" to codec(model.catalog), "state" to state())
            "state" -> {}
            "settings" -> model.update(JSONObject(params))
            "display" -> {
                if (params.containsKey("spectrum_response")) {
                    val speed = params["spectrum_response"]
                    require(speed is Int && speed in 1..5) { "追従速度は1〜5です" }
                }
                params.forEach { (key, value) -> if (model.display.has(key.toString())) model.display.put(key.toString(), value) }
                model.notice(model.display.getString("top_mode").uppercase())
            }
            "user_settings" -> params.forEach { (key, value) ->
                if (key == "key_sound_level") {
                    require(value in listOf("Low", "Mid", "High")) { "操作音の音量が不正です" }
                    model.users.put("key_sound_level", value)
                }
                if (key in listOf("key_sounds", "system_dsp", "external_eq", "external_dsp", "external_spectrum", "music_follow") && value is Boolean) {
                    model.users.put(key.toString(), value)
                    if (key == "music_follow") music.setFollow(value)
                }
            }
            "dsp_cycle" -> {
                if (model.enabled) model.settings.put("preset_key", model.cycle("dsp_cycle", model.settings.getString("preset_key")))
                model.enabled = true
                model.notice(model.preset().getString("name"))
            }
            "dsp_off" -> { model.enabled = false; model.notice("DSP OFF") }
            "eq_cycle" -> model.update(JSONObject().put("eq_mode", model.cycle("eq_cycle", model.settings.getString("eq_mode"))))
            "spectrum_cycle" -> {
                val mode = model.cycle("spectrum_cycle", model.display.getString("mode"))
                model.display.put("mode", mode)
                model.notice(model.catalog.getJSONObject("mode_labels").getString(mode))
            }
            "media" -> when (params["action"]) {
                "volume_up", "volume_down" -> {
                    audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, if (params["action"] == "volume_up") AudioManager.ADJUST_RAISE else AudioManager.ADJUST_LOWER, 0)
                    model.notice("VOL ${(100.0 * audio.getStreamVolume(AudioManager.STREAM_MUSIC) / audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)).toInt()}")
                }
                "att" -> {
                    require(!music.selected || systemDsp.connected() || outputDsp.connected()) { "外部DSPを有効にしてからATTを使用してください" }
                    model.attenuated = !model.attenuated; model.notice(if (model.attenuated) "ATT ON" else "ATT OFF")
                }
                "previous", "next", "toggle" -> if (libraryMode) {
                    when (params["action"]) {
                        "previous" -> player.seekToPreviousMediaItem()
                        "next" -> player.seekToNextMediaItem()
                        "toggle" -> if (player.playWhenReady) player.pause() else {
                            if (player.playbackState == Player.STATE_ENDED) player.seekTo(0)
                            if (startRadioService()) player.play()
                        }
                    }
                } else music.control(params["action"].toString())
                "pause" -> if (libraryMode) player.pause() else if (music.selected) music.pause() else stop()
            }
            "music_select" -> {
                val provider = params["provider"].toString()
                require(provider == "local" || MusicRemote.TARGETS.containsKey(provider)) { "音楽ソースが不正です" }
                if ((provider == "local" && !libraryMode) || (provider != "local" && music.provider != provider)) {
                    stop(); music.select(null)
                    if (provider == "local") libraryMode = true else music.select(provider)
                }
            }
            "music_suspend" -> { music.select(null); if (libraryMode) stop() }
            "library_play" -> playLibrary(params["id"].toString())
            "library_remove" -> {
                val id = params["id"].toString()
                if (libraryMode) for (index in (player.mediaItemCount - 1) downTo 0)
                    if (player.getMediaItemAt(index).mediaId == id) player.removeMediaItem(index)
                library.remove(id)?.let { uri ->
                    try { context.contentResolver.releasePersistableUriPermission(Uri.parse(uri), Intent.FLAG_GRANT_READ_URI_PERMISSION) }
                    catch (_: SecurityException) { }
                }
            }
            "music_status" -> refreshMusic()
            "music_permission" -> music.openPermission()
            "music_launch" -> music.openApp(params["section"]?.toString() ?: "home")
            "home_pin" -> require(home.request()) { "ホーム画面に追加できません。アプリ一覧から長押しで配置してください" }
            "eq_memory" -> {
                val slot = params["slot"].toString()
                val memories = model.users.getJSONObject("eq_memories")
                if (params["save"] == true) memories.put(slot, model.settings.getJSONArray("eq_gains"))
                else if (memories.has(slot)) model.update(JSONObject().put("eq_mode", "User").put("eq_gains", memories.getJSONArray(slot)))
            }
            "radio_play" -> play(params)
            "radio_prepare" -> { music.select(null); stop(false); radioStatus = "connecting"; startRadioService() }
            "radio_stop", "source" -> stop()
            "music_open", "apple_music_open" -> {
                val url = params["url"]?.toString() ?: "https://music.apple.com/jp/search"
                val uri = Uri.parse(url)
                require(uri.scheme == "https" && uri.host in listOf("music.apple.com", "open.spotify.com", "music.line.me")) { "公式URLが必要です" }
                context.startActivity(Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            }
            "diagnostics" -> return mapOf("result" to saveDiagnostics(), "state" to state())
            else -> throw IllegalArgumentException("この機能はAndroid版で準備中です")
        }
        if (!model.users.optBoolean("key_sounds", true)) keySound.close()
        model.save()
        updateDsp()
        publish()
        return mapOf("state" to state())
    }
    private fun stop(stopService: Boolean = true) {
        generation++
        client.dispatcher.cancelAll()
        station = null
        libraryMode = false
        player.stop()
        player.clearMediaItems()
        radioStatus = "stopped"
        error = null
        if (stopService) context.stopService(Intent(context, RadioService::class.java))
    }
    fun addLibraryUris(uris: List<Uri>) {
        workers.submit {
            try {
                val tracks = uris.map { library.describe(it) }
                main.post {
                    try { library.add(tracks); error = null } catch (failure: IllegalArgumentException) { error = failure.message }
                    publish()
                }
            } catch (_: Exception) { main.post { error = "音声ファイルを登録できません。もう一度選択してください"; publish() } }
        }
    }
    private fun playLibrary(id: String) {
        val tracks = library.items()
        val index = tracks.indexOfFirst { it["id"] == id }
        require(index >= 0) { "再生する曲を選択してください" }
        music.select(null)
        stop(false)
        libraryMode = true
        if (!startRadioService()) return
        player.setMediaItems(tracks.map { track -> MediaItem.Builder().setMediaId(track["id"]!!).setUri(track["uri"])
            .setMediaMetadata(MediaMetadata.Builder().setTitle(track["title"]).setArtist(track["artist"]).build()).build() }, index, 0)
        player.prepare()
        player.play()
        updateDsp()
    }
    private fun play(value: Map<*, *>) {
        music.select(null)
        stop(false)
        station = value.toMap()
        val current = ++generation
        radioStatus = "connecting"
        // Start while the user's activity is foreground, before network latency.
        // Resolving first could request an illegal service start after Home/screen off.
        if (!startRadioService()) return
        workers.submit {
            try {
                val transport = RadioResolver(client).resolve(value)
                main.post {
                    if (generation == current) {
                        val metadata = MediaMetadata.Builder().setTitle(value["name"]?.toString()).setArtist("LIVE RADIO").build()
                        val item = MediaItem.Builder().setUri(transport.url).setMediaMetadata(metadata).build()
                        val source = if (transport.token.isNotEmpty()) {
                            ProgressiveMediaSource.Factory(DataSource.Factory { CommunitySource(transport, client) }).createMediaSource(item)
                        } else {
                            val factory = OkHttpDataSource.Factory(client).setDefaultRequestProperties(transport.headers)
                            if (value["service"] == "radiko" || transport.url.contains(".m3u8")) HlsMediaSource.Factory(factory).createMediaSource(item)
                            else ProgressiveMediaSource.Factory(factory).createMediaSource(item)
                        }
                        player.setMediaSource(source)
                        player.prepare()
                        player.play()
                        publish()
                    }
                }
            } catch (failure: Exception) {
                main.post { if (generation == current) {
                    radioStatus = "error"
                    error = if (failure is IllegalArgumentException) failure.message else "配信サービスに接続できません。再接続してください"
                    context.stopService(Intent(context, RadioService::class.java))
                    publish()
                } }
            }
        }
    }
    private fun startRadioService(): Boolean {
        try {
            ContextCompat.startForegroundService(context, Intent(context, RadioService::class.java))
            return true
        } catch (_: RuntimeException) {
            radioStatus = "error"; error = "アプリを開いてから再接続してください"; publish(); return false
        }
    }
}
