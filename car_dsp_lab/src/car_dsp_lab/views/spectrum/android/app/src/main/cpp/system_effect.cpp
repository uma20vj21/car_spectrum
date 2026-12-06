#include "dsp_core.hpp"
#include "effect_abi.hpp"
#include <cerrno>
#include <cstring>
#include <memory>
#include <mutex>
#include <new>
#include <time.h>

namespace {
using namespace cardsp;
using namespace cardsp::abi;
// Worst-case delay memory at 192 kHz is under 40 MiB. The dedicated OS must
// explicitly budget for this; never under-report RAM to bypass policy limits.
constexpr Descriptor description{type, uuid, 0x20000, 16 /* INSERT | INSERT_LAST */, 100, 40000,
    "CAR DSP LAB Shared PCM", "CAR DSP LAB"};
struct Stats {
    uint32_t version = 3, rate = 48000;
    uint64_t frames = 0;
    double peak = 0, input_lufs = 0, gain_db = 0;
    double levels[18]{};
    uint64_t last_process_ns = 0;
    double limiter_db = 0;
    uint64_t source_revision = 0;
};
static_assert(sizeof(Stats) == 208);
struct Effect {
    Interface* itf;
    std::mutex mutex;
    EffectConfig format{};
    Config config{};
    std::unique_ptr<Kernel> kernel;
    std::unique_ptr<Spectrum> spectrum;
    bool enabled = false;
    uint64_t last_process_ns = 0;
    uint64_t source_revision = 0;
    Effect(Interface* interface) : itf(interface) {
        format.input.rate = format.output.rate = 48000;
        format.input.channels = format.output.channels = 3;
        format.input.format = format.output.format = pcm_float;
        format.input.access = 1; format.output.access = 0;
        format.input.mask = format.output.mask = 31;
        renew();
    }
    void renew() { kernel = std::make_unique<Kernel>(format.input.rate); kernel->configure(config); spectrum = std::make_unique<Spectrum>(format.input.rate); last_process_ns = 0; }
};
int32_t descriptor(Handle, Descriptor* out) { if (!out) return -EINVAL; *out = description; return 0; }
int32_t process(Handle handle, Buffer* in, Buffer* out) {
    if (!handle || !in || !out || !in->raw || !out->raw || in->frames != out->frames) return -EINVAL;
    auto& fx = *reinterpret_cast<Effect*>(handle);
    std::lock_guard<std::mutex> lock(fx.mutex);
    const bool floating = fx.format.input.format == pcm_float, add = fx.format.output.access == accumulate;
    const size_t channels = fx.format.input.channels == 1 ? 1 : 2;
    for (size_t frame = 0; frame < in->frames; ++frame) {
        const size_t i = frame * channels;
        const double l = floating ? in->f32[i] : in->s16[i] / 32768.;
        const double r = channels == 1 ? l : floating ? in->f32[i + 1] : in->s16[i + 1] / 32768.;
        double left = l, right = r;
        if (fx.enabled) {
            fx.kernel->process(std::isfinite(l) ? l : 0, std::isfinite(r) ? r : 0);
            left = fx.kernel->left; right = fx.kernel->right;
            fx.spectrum->add(left, right);
        }
        if (channels == 1) left = (left + right) * .5;
        const double result[] = {left, right};
        for (size_t c = 0; c < channels; ++c) {
            if (floating) out->f32[i + c] = static_cast<float>(result[c] + (add ? out->f32[i + c] : 0));
            else {
                const int value = int(std::floor(std::clamp(result[c], -.999, .999) * 32767 + .5)) + (add ? out->s16[i + c] : 0);
                out->s16[i + c] = static_cast<int16_t>(std::clamp(value, -32768, 32767));
            }
        }
    }
    if (fx.enabled) {
        timespec now{};
        if (clock_gettime(CLOCK_BOOTTIME, &now) == 0) fx.last_process_ns = uint64_t(now.tv_sec) * 1000000000ULL + now.tv_nsec;
    }
    return fx.enabled ? 0 : -ENODATA;
}
int32_t command(Handle handle, uint32_t code, uint32_t size, void* data, uint32_t* reply_size, void* reply) {
    if (!handle) return -EINVAL;
    auto& fx = *reinterpret_cast<Effect*>(handle);
    std::lock_guard<std::mutex> lock(fx.mutex);
    auto status = [&](int32_t value) {
        if (!reply_size || !reply || *reply_size < 4) return int32_t(-EINVAL);
        std::memcpy(reply, &value, 4); *reply_size = 4; return int32_t(0);
    };
    try {
        switch (code) {
        case init: fx.renew(); return status(0);
        case set_config: {
            if (!data || size != sizeof(EffectConfig)) return -EINVAL;
            auto value = *static_cast<EffectConfig*>(data);
            if (value.input.rate != value.output.rate || value.input.rate < 8000 || value.input.rate > 192000 || value.input.channels != value.output.channels || (value.input.channels != 1 && value.input.channels != 3) || value.input.format != value.output.format || (value.input.format != pcm16 && value.input.format != pcm_float) || value.output.access > 2 || value.output.access == 1) return status(-EINVAL);
            fx.format = value; fx.renew(); return status(0);
        }
        case get_config:
            if (!reply_size || !reply || *reply_size < sizeof(EffectConfig)) return -EINVAL;
            std::memcpy(reply, &fx.format, sizeof(EffectConfig)); *reply_size = sizeof(EffectConfig); return 0;
        case reset: fx.renew(); return 0;
        case enable: fx.enabled = true; return status(0);
        case disable: fx.enabled = false; return status(0);
        case set_param: {
            if (!data || size < 16) return -EINVAL;
            uint32_t fields[4]; std::memcpy(fields, data, 16);
            if (fields[1] == 4 && fields[2] == 8 && fields[3] == source_key && size == 24) {
                uint64_t revision; std::memcpy(&revision, static_cast<char*>(data)+16,8);
                if (revision != fx.source_revision) { fx.kernel->loudness.reset(); fx.source_revision=revision; }
                return status(0);
            }
            if (fields[1] != 4 || fields[2] != sizeof(Config) || fields[3] != config_key || size != 16 + sizeof(Config)) return status(-EINVAL);
            Config value; std::memcpy(&value, static_cast<char*>(data) + 16, sizeof(value));
            if (!value.valid()) return status(-EINVAL);
            fx.config = value; fx.kernel->configure(value); return status(0);
        }
        case get_param: {
            if (!data || size < 16 || !reply_size || !reply) return -EINVAL;
            uint32_t request[4]; std::memcpy(request, data, 16);
            if (request[1] != 4 || request[3] != stats_key || request[2] < sizeof(Stats) || *reply_size < 16 + sizeof(Stats)) return -EINVAL;
            Stats stats;
            stats.rate = fx.format.input.rate; stats.frames = fx.kernel->frames; stats.peak = fx.kernel->peak;
            stats.input_lufs = fx.kernel->loudness.lufs; stats.gain_db = fx.kernel->loudness.gain_db;
            std::copy(fx.spectrum->levels.begin(), fx.spectrum->levels.end(), stats.levels);
            stats.last_process_ns = fx.last_process_ns;
            stats.limiter_db = fx.kernel->limiter_gain_db(); stats.source_revision=fx.source_revision;
            request[0] = 0; request[2] = sizeof(Stats);
            std::memcpy(reply, request, 16); std::memcpy(static_cast<char*>(reply) + 16, &stats, sizeof(stats));
            *reply_size = 16 + sizeof(Stats); return 0;
        }
        // Device, volume and mode indications require no DSP-specific response.
        case 9: case 10: case 11: case 13: case 19: return 0;
        case 20: return status(0); // OFFLOAD: software-only descriptor never advertises support.
        default: return -EINVAL;
        }
    } catch (const std::bad_alloc&) { return status(-ENOMEM); }
}
Interface interface{process, command, descriptor, nullptr};
int32_t create(const Uuid* id, int32_t session, int32_t, Handle* out) {
    if (!id || !out || std::memcmp(id, &uuid, sizeof(uuid)) != 0 || session != 0) return -EINVAL;
    try { *out = reinterpret_cast<Handle>(new Effect(&interface)); return 0; }
    catch (const std::bad_alloc&) { return -ENOMEM; }
}
int32_t release(Handle handle) { if (!handle) return -EINVAL; delete reinterpret_cast<Effect*>(handle); return 0; }
int32_t library_descriptor(const Uuid* id, Descriptor* out) {
    if (!id || !out || std::memcmp(id, &uuid, sizeof(uuid)) != 0) return -EINVAL;
    *out = description; return 0;
}
} // namespace

extern "C" {
__attribute__((visibility("default"))) cardsp::abi::Library AELI{
    0x41454c54, 0x30000, "CAR DSP LAB System Effect", "CAR DSP LAB", create, release, library_descriptor, nullptr};
}
