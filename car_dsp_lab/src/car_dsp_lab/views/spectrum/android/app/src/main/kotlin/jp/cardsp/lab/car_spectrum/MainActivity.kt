package jp.cardsp.lab.car_spectrum

import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import io.flutter.plugin.common.EventChannel

class MainActivity : FlutterActivity() {
    @Deprecated("Android activity result compatibility")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: android.content.Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != 203 || resultCode != android.app.Activity.RESULT_OK || data == null) return
        val uris = (data.clipData?.let { clip -> (0 until clip.itemCount).map { clip.getItemAt(it).uri } }
            ?: listOfNotNull(data.data)).distinct().take(100)
        val accepted = uris.filter { uri ->
            try { contentResolver.takePersistableUriPermission(uri, android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION); true }
            catch (_: SecurityException) { false }
        }
        RadioEngine.get(applicationContext).addLibraryUris(accepted)
    }
    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grants: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grants)
        if (requestCode == 202) {
            RadioEngine.get(applicationContext).command("user_settings", mapOf("external_spectrum" to
                (grants.isNotEmpty() && grants[0] == android.content.pm.PackageManager.PERMISSION_GRANTED)))
        }
    }
    override fun onPostResume() {
        super.onPostResume()
        if (intent.getBooleanExtra("pin_home", false)) {
            intent.removeExtra("pin_home")
            android.os.Handler(mainLooper).postDelayed({ if (!isFinishing) HomeShortcut(this).request() }, 800)
        }
    }
    override fun onNewIntent(intent: android.content.Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
    }
    override fun onStart() {
        super.onStart()
        RadioEngine.get(applicationContext).also { it.uiVisible = true; it.refreshMusic() }
    }
    override fun onStop() {
        RadioEngine.get(applicationContext).uiVisible = false
        super.onStop()
    }
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val engine = RadioEngine.get(applicationContext)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "car_dsp/android")
            .setMethodCallHandler { call, result ->
                try {
                    if (call.method == "library_pick") {
                        val picker = android.content.Intent(android.content.Intent.ACTION_OPEN_DOCUMENT)
                            .addCategory(android.content.Intent.CATEGORY_OPENABLE).setType("audio/*")
                            .putExtra(android.content.Intent.EXTRA_ALLOW_MULTIPLE, true)
                            .addFlags(android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION or android.content.Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION)
                        @Suppress("DEPRECATION")
                        startActivityForResult(picker, 203)
                        result.success(mapOf("state" to engine.state()))
                        return@setMethodCallHandler
                    }
                    if (call.method == "spectrum_enable") {
                        if (engine.externalSpectrum.permitted()) {
                            result.success(engine.command("user_settings", mapOf("external_spectrum" to true)))
                        } else {
                            androidx.core.app.ActivityCompat.requestPermissions(this,
                                arrayOf(android.Manifest.permission.RECORD_AUDIO), 202)
                            result.success(mapOf("state" to engine.state()))
                        }
                        return@setMethodCallHandler
                    }
                    result.success(engine.command(call.method, call.arguments as? Map<*, *> ?: emptyMap<Any, Any>()))
                } catch (error: Exception) {
                    // Never expose transport tokens or signed URLs to Flutter/logcat.
                    result.error("operation", error.message ?: "Android操作に失敗しました", null)
                }
            }
        EventChannel(flutterEngine.dartExecutor.binaryMessenger, "car_dsp/android/events")
            .setStreamHandler(object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, sink: EventChannel.EventSink) {
                    engine.events = { sink.success(it) }
                    engine.publish()
                }
                override fun onCancel(arguments: Any?) { engine.events = null }
            })
    }
}
