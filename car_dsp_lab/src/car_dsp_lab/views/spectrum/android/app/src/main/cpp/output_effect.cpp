#include <jni.h>
#include <SLES/OpenSLES.h>
#include <SLES/OpenSLES_Android.h>
#include <cstdint>
#include <cstdio>
#include <memory>
#include <cstring>
#include <vector>
#include "dsp_core.hpp"

// Public NDK AndroidEffect interface; no hidden Java APIs or platform libraries.
// Android's effect parameter command ABI uses a status/psize/vsize header,
// one 32-bit parameter key, and its 16- or 32-bit value (native byte order).
struct OutputEffect {
    SLObjectItf engine = nullptr, mix = nullptr;
    SLAndroidEffectItf effects = nullptr;
    SLInterfaceID_ uuid{};
    bool created = false;
    ~OutputEffect() {
        if (created) {
            (*effects)->SetEnabled(effects, &uuid, SL_BOOLEAN_FALSE);
            (*effects)->ReleaseEffect(effects, &uuid);
        }
        if (mix) (*mix)->Destroy(mix);
        if (engine) (*engine)->Destroy(engine);
    }
};

extern "C" JNIEXPORT jlong JNICALL
Java_jp_cardsp_lab_car_1spectrum_NativeReverb_create(JNIEnv* env, jobject, jstring text) {
    auto value = std::make_unique<OutputEffect>();
    const char* chars = env->GetStringUTFChars(text, nullptr);
    if (!chars) return 0;
    unsigned a, b, c, d, n[6];
    const int fields = std::sscanf(chars, "%8x-%4x-%4x-%4x-%2x%2x%2x%2x%2x%2x",
        &a, &b, &c, &d, &n[0], &n[1], &n[2], &n[3], &n[4], &n[5]);
    env->ReleaseStringUTFChars(text, chars);
    if (fields != 10) return 0;
    value->uuid.time_low = a; value->uuid.time_mid = static_cast<SLuint16>(b);
    value->uuid.time_hi_and_version = static_cast<SLuint16>(c);
    value->uuid.clock_seq = static_cast<SLuint16>(d);
    for (int i = 0; i < 6; ++i) value->uuid.node[i] = static_cast<SLuint8>(n[i]);
    if (slCreateEngine(&value->engine, 0, nullptr, 0, nullptr, nullptr) != SL_RESULT_SUCCESS) return 0;
    if ((*value->engine)->Realize(value->engine, SL_BOOLEAN_FALSE) != SL_RESULT_SUCCESS) return 0;
    SLEngineItf factory = nullptr;
    if ((*value->engine)->GetInterface(value->engine, SL_IID_ENGINE, &factory) != SL_RESULT_SUCCESS) return 0;
    const SLInterfaceID interfaces[] = {SL_IID_ANDROIDEFFECT};
    const SLboolean required[] = {SL_BOOLEAN_TRUE};
    if ((*factory)->CreateOutputMix(factory, &value->mix, 1, interfaces, required) != SL_RESULT_SUCCESS) return 0;
    if ((*value->mix)->Realize(value->mix, SL_BOOLEAN_FALSE) != SL_RESULT_SUCCESS) return 0;
    if ((*value->mix)->GetInterface(value->mix, SL_IID_ANDROIDEFFECT, &value->effects) != SL_RESULT_SUCCESS) return 0;
    if ((*value->effects)->CreateEffect(value->effects, &value->uuid) != SL_RESULT_SUCCESS) return 0;
    value->created = true;
    return reinterpret_cast<jlong>(value.release());
}

extern "C" JNIEXPORT jboolean JNICALL
Java_jp_cardsp_lab_car_1spectrum_NativeReverb_set(JNIEnv*, jobject, jlong handle, jint key, jint input, jboolean narrow) {
    auto* value = reinterpret_cast<OutputEffect*>(handle);
    if (!value) return false;
    struct { int32_t status; uint32_t psize, vsize; int32_t param, data; } command{};
    command.psize = 4; command.vsize = narrow ? 2 : 4;
    command.param = key; command.data = input;
    int32_t reply = -1; SLuint32 size = sizeof(reply);
    const SLresult result = (*value->effects)->SendCommand(value->effects, &value->uuid,
        5 /* EFFECT_CMD_SET_PARAM */, 16 + command.vsize, &command, &size, &reply);
    return result == SL_RESULT_SUCCESS && size == sizeof(reply) && reply == 0;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_jp_cardsp_lab_car_1spectrum_NativeReverb_enable(JNIEnv*, jobject, jlong handle, jboolean on) {
    auto* value = reinterpret_cast<OutputEffect*>(handle);
    return value && (*value->effects)->SetEnabled(value->effects, &value->uuid,
        on ? SL_BOOLEAN_TRUE : SL_BOOLEAN_FALSE) == SL_RESULT_SUCCESS;
}

extern "C" JNIEXPORT void JNICALL
Java_jp_cardsp_lab_car_1spectrum_NativeReverb_destroy(JNIEnv*, jobject, jlong handle) {
    delete reinterpret_cast<OutputEffect*>(handle);
}

extern "C" JNIEXPORT jint JNICALL
Java_jp_cardsp_lab_car_1spectrum_NativeReverb_isEnabled(JNIEnv*, jobject, jlong handle) {
    auto* value = reinterpret_cast<OutputEffect*>(handle);
    SLboolean enabled = SL_BOOLEAN_FALSE;
    if (!value || (*value->effects)->IsEnabled(value->effects, &value->uuid, &enabled) != SL_RESULT_SUCCESS) return -1;
    return enabled == SL_BOOLEAN_TRUE ? 1 : 0;
}

extern "C" JNIEXPORT jlong JNICALL
Java_jp_cardsp_lab_car_1spectrum_NativeSystemDsp_create(JNIEnv* env, jobject obj, jstring id) {
    return Java_jp_cardsp_lab_car_1spectrum_NativeReverb_create(env, obj, id);
}
extern "C" JNIEXPORT jboolean JNICALL
Java_jp_cardsp_lab_car_1spectrum_NativeSystemDsp_enable(JNIEnv* env, jobject obj, jlong h, jboolean on) {
    return Java_jp_cardsp_lab_car_1spectrum_NativeReverb_enable(env, obj, h, on);
}
extern "C" JNIEXPORT jint JNICALL
Java_jp_cardsp_lab_car_1spectrum_NativeSystemDsp_isEnabled(JNIEnv* env, jobject obj, jlong h) {
    return Java_jp_cardsp_lab_car_1spectrum_NativeReverb_isEnabled(env, obj, h);
}
extern "C" JNIEXPORT void JNICALL
Java_jp_cardsp_lab_car_1spectrum_NativeSystemDsp_destroy(JNIEnv* env, jobject obj, jlong h) {
    Java_jp_cardsp_lab_car_1spectrum_NativeReverb_destroy(env, obj, h);
}
extern "C" JNIEXPORT jboolean JNICALL
Java_jp_cardsp_lab_car_1spectrum_NativeSystemDsp_configure(JNIEnv* env, jobject, jlong h, jbyteArray input) {
    auto* value = reinterpret_cast<OutputEffect*>(h);
    if (!value || !input || env->GetArrayLength(input) != sizeof(cardsp::Config)) return false;
    struct { int32_t status; uint32_t psize, vsize, key; cardsp::Config config; } packet{};
    static_assert(offsetof(decltype(packet), config) == 16);
    packet.psize = 4; packet.vsize = sizeof(cardsp::Config); packet.key = cardsp::config_key;
    env->GetByteArrayRegion(input, 0, sizeof(cardsp::Config), reinterpret_cast<jbyte*>(&packet.config));
    if (env->ExceptionCheck() || !packet.config.valid()) return false;
    int32_t reply = -1; SLuint32 size = 4;
    return (*value->effects)->SendCommand(value->effects, &value->uuid, 5, sizeof(packet), &packet, &size, &reply) == SL_RESULT_SUCCESS && size == 4 && reply == 0;
}
extern "C" JNIEXPORT jbyteArray JNICALL
Java_jp_cardsp_lab_car_1spectrum_NativeSystemDsp_stats(JNIEnv* env, jobject, jlong h) {
    auto* value = reinterpret_cast<OutputEffect*>(h);
    if (!value) return nullptr;
    uint32_t request[] = {0,4,208,cardsp::stats_key};
    std::array<uint8_t,224> reply{}; SLuint32 size = reply.size();
    if ((*value->effects)->SendCommand(value->effects, &value->uuid, 8, sizeof(request), request, &size, reply.data()) != SL_RESULT_SUCCESS || (size != 200 && size != 208 && size != 224)) return nullptr;
    int32_t status; std::memcpy(&status, reply.data(), 4); if (status != 0) return nullptr;
    const jsize payload = size - 16;
    jbyteArray result = env->NewByteArray(payload);
    if (result) env->SetByteArrayRegion(result, 0, payload, reinterpret_cast<jbyte*>(reply.data() + 16));
    return result;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_jp_cardsp_lab_car_1spectrum_NativeSystemDsp_source(JNIEnv*, jobject, jlong h, jlong revision) {
    auto* value = reinterpret_cast<OutputEffect*>(h);
    if (!value) return false;
    struct { int32_t status; uint32_t psize,vsize,key; uint64_t revision; } packet{};
    packet.psize=4; packet.vsize=8; packet.key=cardsp::source_key; packet.revision=revision;
    int32_t reply=-1; SLuint32 size=4;
    return (*value->effects)->SendCommand(value->effects,&value->uuid,5,sizeof(packet),&packet,&size,&reply)==SL_RESULT_SUCCESS && size==4 && reply==0;
}
extern "C" JNIEXPORT jdoubleArray JNICALL
Java_jp_cardsp_lab_car_1spectrum_NativeSystemDsp_reference(JNIEnv* env, jobject, jbyteArray data, jint rate, jdoubleArray input) {
    if (!data || !input || env->GetArrayLength(data) != sizeof(cardsp::Config) || rate < 8000 || rate > 192000) return nullptr;
    cardsp::Config config;
    env->GetByteArrayRegion(data, 0, sizeof(config), reinterpret_cast<jbyte*>(&config));
    if (!config.valid() || env->ExceptionCheck()) return nullptr;
    const jsize size = env->GetArrayLength(input);
    if (size % 2 != 0 || size > 192000 * 20) return nullptr;
    std::vector<double> in(size), out(size);
    env->GetDoubleArrayRegion(input, 0, size, in.data());
    if (env->ExceptionCheck()) return nullptr;
    cardsp::Kernel kernel(rate); kernel.configure(config);
    for (jsize i = 0; i < size; i += 2) { kernel.process(in[i], in[i + 1]); out[i] = kernel.left; out[i + 1] = kernel.right; }
    auto result = env->NewDoubleArray(size);
    if (result) env->SetDoubleArrayRegion(result, 0, size, out.data());
    return result;
}
