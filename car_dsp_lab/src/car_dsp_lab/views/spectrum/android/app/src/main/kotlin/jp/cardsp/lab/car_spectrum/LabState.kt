package jp.cardsp.lab.car_spectrum

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

fun codec(value: Any?): Any? = when (value) {
    is JSONObject -> value.keys().asSequence().associateWith { codec(value.opt(it)) }
    is JSONArray -> (0 until value.length()).map { codec(value.opt(it)) }
    JSONObject.NULL -> null
    else -> value
}

/** Models and persistence, separate from the player and Flutter channels. */
class LabState(context: Context) {
    val catalog = JSONObject(context.assets.open("catalog.json").bufferedReader().use { it.readText() })
    private val store = context.getSharedPreferences("car_dsp_lab", Context.MODE_PRIVATE)
    val settings = JSONObject(catalog.getJSONObject("defaults").toString())
    val display = JSONObject(catalog.getJSONObject("display_defaults").toString())
    val users = JSONObject().put("key_sounds", true).put("key_sound_level", "Mid")
        .put("eq_curves", JSONObject()).put("eq_memories", JSONObject())
    var enabled = false
    var attenuated = false
    var notice = JSONObject().put("serial", 0)
    init {
        try {
            val saved = JSONObject(store.getString("settings", "{}")!!)
            update(saved)
            merge(display, JSONObject(store.getString("display", "{}")!!))
            merge(users, JSONObject(store.getString("users", "{}")!!))
            if (users.optString("key_sound_level") !in listOf("Low", "Mid", "High")) users.put("key_sound_level", "Mid")
            enabled = store.getBoolean("dsp", false)
        } catch (_: Exception) { /* Invalid preferences must not stop startup. */ }
    }
    private fun merge(target: JSONObject, patch: JSONObject) { patch.keys().forEach { target.put(it, patch.get(it)) } }
    fun notice(text: String) { notice = JSONObject().put("serial", notice.optInt("serial") + 1).put("text", text) }
    fun cycle(key: String, current: String): String {
        val values = catalog.getJSONArray(key)
        val choices = (0 until values.length()).map { values.getString(it) }
        return choices[(choices.indexOf(current) + 1).mod(choices.size)]
    }
    fun update(patch: JSONObject) {
        val choices = catalog.getJSONObject("choices")
        val ranges = catalog.getJSONObject("ranges")
        patch.keys().forEach { key ->
            require(settings.has(key)) { "不明なDSP設定です" }
            val value = patch.get(key)
            if (ranges.has(key)) {
                val limits = ranges.getJSONArray(key)
                require(value is Number && value.toDouble().isFinite() && value.toDouble() >= limits.getDouble(0) && value.toDouble() <= limits.getDouble(1)) { "DSP設定が範囲外です" }
            }
            if (choices.has(key)) {
                val list = choices.getJSONArray(key)
                require((0 until list.length()).any { list.get(it) == value }) { "DSPの選択が不正です" }
            }
            if (key == "eq_gains") {
                require(value is JSONArray && value.length() == 9 && (0 until 9).all { value.getDouble(it).isFinite() && kotlin.math.abs(value.getDouble(it)) <= 9 }) { "EQは9帯域・±9dBです" }
            }
            if (key == "preset_key") require(presets().any { it.getString("key") == value }) { "音場が不正です" }
        }
        if (settings.optString("eq_mode") == "User") users.getJSONObject("eq_curves").put("kenwood", settings.getJSONArray("eq_gains"))
        merge(settings, patch)
        val mode = settings.getString("eq_mode")
        require(mode in listOf("Rock", "Pops", "Dance", "Vocal", "Flat", "User")) { "EQモードが不正です" }
        if (patch.has("eq_mode")) {
            settings.put("eq_gains", if (mode == "User") patch.optJSONArray("eq_gains") ?: users.getJSONObject("eq_curves").optJSONArray("kenwood") ?: JSONArray(List(9) { 0.0 }) else catalog.getJSONObject("eq_curves").getJSONArray(mode))
            notice(mode)
        }
        if (mode == "User") users.getJSONObject("eq_curves").put("kenwood", settings.getJSONArray("eq_gains"))
    }
    fun presets(): List<JSONObject> = catalog.getJSONArray("presets").let { list -> (0 until list.length()).map { list.getJSONObject(it) } }
    fun preset(): JSONObject = presets().first { it.getString("key") == settings.getString("preset_key") }
    fun save() { store.edit().putString("settings", settings.toString()).putString("display", display.toString()).putString("users", users.toString()).putBoolean("dsp", enabled).apply() }
}
