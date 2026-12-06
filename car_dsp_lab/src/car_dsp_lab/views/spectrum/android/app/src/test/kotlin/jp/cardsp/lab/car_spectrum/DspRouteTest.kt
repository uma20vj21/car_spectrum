package jp.cardsp.lab.car_spectrum

import org.junit.Assert.*
import org.junit.Test

class DspRouteTest {
    @Test fun commonRequestNeverFallsBackToDifferentReverbOrEq() {
        for (connected in listOf(false,true)) {
            val route = DspRoute(true,connected,true,true)
            assertFalse(route.compatibilityAllowed)
            assertFalse(route.sessionEqAllowed)
            assertEquals(if (connected) "shared_pcm" else "shared_unavailable",route.mode(true))
            assertEquals(if (connected) "shared_pcm" else "app_pcm",route.mode(false))
        }
    }
    @Test fun compatibilityRequiresAnExplicitChoiceAndCannotDoubleTheCommonKernel() {
        assertTrue(DspRoute(false,false,true,true).compatibilityAllowed)
        assertFalse(DspRoute(false,true,true,true).compatibilityAllowed)
        assertFalse(DspRoute(false,false,true,true).sessionEqAllowed)
        assertTrue(DspRoute(false,false,false,true).sessionEqAllowed)
    }
}
