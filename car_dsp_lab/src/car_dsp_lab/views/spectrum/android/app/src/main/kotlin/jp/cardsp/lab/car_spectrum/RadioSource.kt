package jp.cardsp.lab.car_spectrum

import android.net.Uri
import android.util.Base64
import androidx.media3.common.C
import androidx.media3.datasource.BaseDataSource
import androidx.media3.datasource.DataSpec
import okhttp3.*
import okio.ByteString
import org.json.JSONObject
import java.io.IOException
import java.util.UUID
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit

data class RadioTransport(val url: String, val token: String = "", val headers: Map<String, String> = emptyMap())

/** Normal public player sessions; the actual radiko area is never overridden. */
class RadioResolver(private val client: OkHttpClient) {
    private fun request(url: String, headers: Map<String, String> = emptyMap()): Response {
        val builder = Request.Builder().url(url).header("User-Agent", "Mozilla/5.0")
        headers.forEach { (key, value) -> builder.header(key, value) }
        return client.newCall(builder.build()).execute().also {
            if (!it.isSuccessful) { it.close(); throw IOException("配信サービスに接続できません") }
        }
    }
    fun resolve(station: Map<*, *>): RadioTransport {
        val id = station["id"]?.toString() ?: ""
        require(id.matches(Regex("[A-Za-z0-9_-]{1,80}"))) { "局IDが不正です" }
        return when (station["service"]) {
            "jcba" -> request("https://www.jcbasimul.com/api/select_stream?station=$id&channel=0&quality=high&burst=5",
                mapOf("Referer" to "https://www.jcbasimul.com/$id/rawplayer")).use {
                val body = JSONObject(it.body!!.string())
                require(body.optInt("code") == 200) { "この局は現在配信を利用できません" }
                val url = body.getString("location")
                require(Uri.parse(url).scheme == "wss") { "配信形式が変更されています" }
                RadioTransport(url, body.getString("token"))
            }
            "radiko" -> {
                val headers = mutableMapOf("X-Radiko-App" to "pc_html5", "X-Radiko-App-Version" to "0.0.1",
                    "X-Radiko-Device" to "pc", "X-Radiko-User" to "dummy_user")
                val key = "bcd151073c03b352e1ef2fd66c32209da9ca0afa".toByteArray()
                request("https://radiko.jp/v2/api/auth1", headers).use {
                    val token = it.header("X-Radiko-AuthToken") ?: throw IOException("radiko認証形式が変更されています")
                    val offset = it.header("X-Radiko-KeyOffset")?.toIntOrNull() ?: -1
                    val length = it.header("X-Radiko-KeyLength")?.toIntOrNull() ?: -1
                    require(offset >= 0 && length > 0 && offset + length <= key.size) { "radiko認証形式が変更されています" }
                    headers["X-Radiko-AuthToken"] = token
                    headers["X-Radiko-PartialKey"] = Base64.encodeToString(key.copyOfRange(offset, offset + length), Base64.NO_WRAP)
                }
                val area = request("https://radiko.jp/v2/api/auth2", headers).use { it.body!!.string().trim().substringBefore(',') }
                require(area.matches(Regex("JP([1-9]|[1-3][0-9]|4[0-7])"))) { "聴取エリアを確認できません" }
                val directory = request("https://radiko.jp/v3/station/list/$area.xml").use { it.body!!.string() }
                require(Regex("<id>\\s*${Regex.escape(id)}\\s*</id>").containsMatchIn(directory)) { "この局は回線のradiko聴取エリア外です。JCBAを選択してください" }
                RadioTransport("https://alliance-stream-radiko.smartstream.ne.jp/so/playlist.m3u8?station_id=$id&l=15&lsid=${UUID.randomUUID().toString().replace("-", "")}&type=b",
                    headers = mapOf("X-Radiko-AuthToken" to headers["X-Radiko-AuthToken"]!!, "X-Radiko-AreaId" to area))
            }
            "direct" -> {
                val url = station["url"]?.toString() ?: ""
                val uri = Uri.parse(url)
                require(uri.scheme == "https" && !uri.host.isNullOrEmpty() && !uri.encodedAuthority.orEmpty().contains('@')) { "HTTPSの配信URLが必要です" }
                RadioTransport(url)
            }
            else -> throw IOException("不明な配信サービスです")
        }
    }
}

/** Feed JCBA Ogg bytes to Media3's normal extractor/decoder; bounded, cancellable. */
class CommunitySource(private val transport: RadioTransport, private val client: OkHttpClient) : BaseDataSource(true) {
    private val queue = ArrayBlockingQueue<ByteArray>(128)
    @Volatile private var stopped = false
    @Volatile private var failure: IOException? = null
    private var socket: WebSocket? = null
    private var packet = ByteArray(0)
    private var position = 0
    override fun open(spec: DataSpec): Long {
        require(spec.position == 0L) { "ライブ受信はシークできません" }
        transferInitializing(spec)
        stopped = false
        socket = client.newWebSocket(Request.Builder().url(transport.url)
            .header("Origin", "https://www.jcbasimul.com")
            .header("Sec-WebSocket-Protocol", "listener.fmplapla.com").build(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) { webSocket.send(transport.token) }
            override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                if (!stopped && !queue.offer(bytes.toByteArray())) {
                    failure = IOException("配信バッファが満杯になりました。再接続してください")
                    webSocket.cancel()
                }
            }
            override fun onMessage(webSocket: WebSocket, text: String) { failure = IOException("配信音声を受信できません") }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { if (!stopped) failure = IOException("配信との接続が途切れました") }
            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) { if (!stopped) failure = IOException("配信が終了しました") }
        })
        transferStarted(spec)
        return C.LENGTH_UNSET.toLong()
    }
    override fun read(buffer: ByteArray, offset: Int, length: Int): Int {
        if (length == 0) return 0
        val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(15)
        while (position >= packet.size && !stopped) {
            failure?.let { throw it }
            val next = queue.poll(250, TimeUnit.MILLISECONDS)
            if (next != null) { packet = next; position = 0; break }
            if (System.nanoTime() >= deadline) throw IOException("配信が途切れました")
        }
        if (stopped) return C.RESULT_END_OF_INPUT
        val count = minOf(length, packet.size - position)
        packet.copyInto(buffer, offset, position, position + count)
        position += count
        bytesTransferred(count)
        return count
    }
    override fun getUri(): Uri = Uri.parse(transport.url)
    override fun close() {
        stopped = true
        socket?.cancel()
        socket = null
        queue.clear()
        transferEnded()
    }
}
