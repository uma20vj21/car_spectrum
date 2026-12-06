package jp.cardsp.lab.car_spectrum

import androidx.annotation.Keep

@Keep
class NativeSystemDsp {
    companion object {
        const val UUID = "84e6e970-32e5-4e51-9c20-647078373730"
        init { System.loadLibrary("car_output_effect") }
    }
    external fun create(uuid: String): Long
    external fun configure(handle: Long, data: ByteArray): Boolean
    external fun source(handle: Long, revision: Long): Boolean
    external fun stats(handle: Long): ByteArray?
    external fun enable(handle: Long, on: Boolean): Boolean
    external fun isEnabled(handle: Long): Int
    external fun destroy(handle: Long)
    external fun reference(data: ByteArray, rate: Int, input: DoubleArray): DoubleArray
}
