package jp.cardsp.lab.car_spectrum

import android.content.Context
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.provider.OpenableColumns
import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest

/** User-selected documents. Does not scan subscription caches. */
class AudioLibrary(private val context: Context) {
    private val preferences = context.getSharedPreferences("audio_library", Context.MODE_PRIVATE)
    private var tracks = try { JSONArray(preferences.getString("tracks", "[]")) } catch (_: Exception) { JSONArray() }
    fun items(): List<Map<String, String>> = (0 until tracks.length()).mapNotNull { index ->
        val item = tracks.optJSONObject(index) ?: return@mapNotNull null
        if (item.optString("id").isBlank() || item.optString("uri").isBlank()) return@mapNotNull null
        listOf("id", "uri", "title", "artist").associateWith { item.optString(it) }
    }
    fun describe(uri: Uri): Map<String, String> {
        require(uri.scheme == "content") { "音声ファイルを選択してください" }
        var title = "Audio"
        context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
            if (it.moveToFirst()) title = it.getString(0) ?: title
        }
        var artist = ""
        val reader = MediaMetadataRetriever()
        try {
            reader.setDataSource(context, uri)
            title = reader.extractMetadata(MediaMetadataRetriever.METADATA_KEY_TITLE)?.takeIf { it.isNotBlank() } ?: title
            artist = reader.extractMetadata(MediaMetadataRetriever.METADATA_KEY_ARTIST) ?: ""
        } catch (_: RuntimeException) {
            // ExoPlayer reports unsupported/protected documents at playback.
        } finally { reader.release() }
        val id = MessageDigest.getInstance("SHA-256").digest(uri.toString().toByteArray())
            .joinToString("") { "%02x".format(it) }
        return mapOf("id" to id, "uri" to uri.toString(), "title" to title, "artist" to artist)
    }
    fun add(values: List<Map<String, String>>) {
        val combined = (items() + values).distinctBy { it["id"] }
        require(combined.size <= 500) { "ライブラリは500曲まで登録できます" }
        tracks = JSONArray(combined.map { JSONObject(it) })
        preferences.edit().putString("tracks", tracks.toString()).apply()
    }
    fun remove(id: String): String? {
        val previous = items()
        tracks = JSONArray(previous.filter { it["id"] != id }.map { JSONObject(it) })
        preferences.edit().putString("tracks", tracks.toString()).apply()
        return previous.firstOrNull { it["id"] == id }?.get("uri")
    }
    fun snapshot(): Map<String, Any?> = mapOf("tracks" to items().map { it - "uri" }, "dsp_path" to "radio_pcm")
}
