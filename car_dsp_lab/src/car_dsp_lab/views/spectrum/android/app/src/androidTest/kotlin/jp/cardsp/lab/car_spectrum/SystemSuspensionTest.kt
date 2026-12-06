package jp.cardsp.lab.car_spectrum

import android.content.ComponentName
import android.content.Intent
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SystemSuspensionTest {
    private fun verify(playerFirst: Boolean, lowLatency: Boolean = false) {
        val ins = InstrumentationRegistry.getInstrumentation()
        val context = ins.targetContext
        val audio=context.getSystemService(android.media.AudioManager::class.java)
        val fx = SystemDsp(context)
        assumeTrue("Registered owned system image required",fx.installed)
        val model = LabState(context)
        fun connect() {
            fx.synchronize(true,DspParameters.config(model.settings,model.presets().first { it.getString("name")=="Church" },true,false))
            assertTrue(fx.connected())
        }
        fun play() {
            context.startActivity(Intent().setComponent(ComponentName(ins.context.packageName,OwnedAudioActivity::class.java.name))
                .putExtra("session_eq",true).putExtra("continuous",true).putExtra("low_latency",lowLatency)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK))
            val deadline=android.os.SystemClock.elapsedRealtime()+3500
            while (!audio.isMusicActive && android.os.SystemClock.elapsedRealtime()<deadline) Thread.sleep(50)
            assertTrue("Foreign player must start",audio.isMusicActive)
        }
        try {
            if (playerFirst) { play(); connect() } else { connect(); play() }
            Thread.sleep(2800)
            val before=fx.snapshot()
            Thread.sleep(700)
            val state=fx.snapshot()
            assertTrue("Common DSP must advance with foreign EQ enabled: $state",(state["frames"] as Long)-(before["frames"] as Long)>20000)
            assertEquals(true,state["processing"])
            assertEquals(false,state["route_unconfirmed"])
            assertTrue((state["peak"] as Double)>.001)
            println("SYSTEM_COEXIST player_first=$playerFirst low_latency_request=$lowLatency $state")
            Thread.sleep(4500)
        } finally { fx.close() }
    }
    @Test fun commonSurvivesSessionEqEnabledAfterIt()=verify(false)
    @Test fun commonCanAttachAfterSessionEq()=verify(true)
    @Test fun lowLatencyRequestStillTraversesCommonMix()=verify(false,true)
}
