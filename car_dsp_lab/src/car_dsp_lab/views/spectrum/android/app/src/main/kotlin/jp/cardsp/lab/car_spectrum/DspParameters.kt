package jp.cardsp.lab.car_spectrum

import org.json.JSONObject
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** One parameter mapping for the app player and the registered system effect. */
object DspParameters {
    fun config(settings: JSONObject, preset: JSONObject, enabled: Boolean, att: Boolean): DspConfig {
        val nuance = mapOf("Low" to 1.0, "Mid" to 2.5, "High" to 4.0)[settings.getString("nuance")] ?: 2.5
        val taps = preset.getJSONArray("taps_ms")
        return DspConfig(
            gains = DoubleArray(9) { settings.getJSONArray("eq_gains").getDouble(it) }, enabled = enabled, att = att,
            early = preset.optDouble("early") * settings.optDouble("early_pct", 100.0) / 100 * nuance,
            late = preset.optDouble("late") * settings.optDouble("late_pct", 100.0) / 100 * nuance * .78,
            taps = DoubleArray(taps.length()) { taps.getDouble(it) }, decay = preset.optDouble("decay_s"),
            pre = preset.optDouble("pre_ms"), echo = preset.optDouble("echo") * nuance * settings.optDouble("echo_pct", 100.0) / 100,
            feedback = preset.optDouble("feedback"), echoMs = preset.optDouble("echo_ms"), cutoff = preset.getJSONArray("tail_hz").getDouble(1),
            dbb = settings.getInt("dbb_step"), position = settings.getString("position"),
            room = if (settings.getString("position") == "All") 1.0 else mapOf("Small" to .78, "Medium" to 1.0, "Large" to 1.23)[settings.getString("room")] ?: 1.0,
            compression = settings.getInt("compression"), bassDb = settings.getDouble("bass_db"), trebleDb = settings.getDouble("treble_db"), rear = settings.getDouble("rear_pct") / 100)
    }
    fun encode(c: DspConfig): ByteArray {
        require(c.taps.size <= 16)
        val out = ByteBuffer.allocate(328).order(ByteOrder.LITTLE_ENDIAN)
        out.putInt(1).putInt(if (c.enabled) 1 else 0).putInt(if (c.att) 1 else 0)
            .putInt(listOf("All", "Front Right", "Front Left", "Front", "Rear").indexOf(c.position).coerceAtLeast(0))
            .putInt(c.dbb).putInt(c.compression).putInt(c.taps.size).putInt(0)
        c.gains.forEach { out.putDouble(it) }
        doubleArrayOf(c.early,c.late,c.decay,c.pre,c.echo,c.feedback,c.echoMs,c.cutoff,c.room,c.bassDb,c.trebleDb,c.rear).forEach { out.putDouble(it) }
        repeat(16) { out.putDouble(c.taps.getOrElse(it) { 0.0 }) }
        return out.array()
    }
}
