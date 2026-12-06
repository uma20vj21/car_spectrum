#pragma once
#include <cstddef>
#include <cstdint>

// Legacy Android effect ABI subset, from AOSP android13-release audio_effect.h
// (Apache-2.0). Full reference headers and provenance live in vendor/android_setup/aosp_effect.
namespace cardsp::abi {
struct Uuid { uint32_t low; uint16_t mid, high, seq; uint8_t node[6]; };
static_assert(sizeof(Uuid) == 16);
struct Descriptor { Uuid type, uuid; uint32_t api, flags; uint16_t cpu, memory; char name[64], implementor[64]; };
struct Buffer { size_t frames; union { void* raw; float* f32; int16_t* s16; }; };
using BufferFunction = int32_t (*)(void*, Buffer*);
struct Provider { BufferFunction get, release; void* cookie; };
struct BufferConfig { Buffer buffer; uint32_t rate, channels; Provider provider; uint8_t format, access; uint16_t mask; };
struct EffectConfig { BufferConfig input, output; };
struct Interface;
using Handle = Interface**;
struct Interface {
    int32_t (*process)(Handle, Buffer*, Buffer*);
    int32_t (*command)(Handle, uint32_t, uint32_t, void*, uint32_t*, void*);
    int32_t (*descriptor)(Handle, Descriptor*);
    int32_t (*reverse)(Handle, Buffer*, Buffer*);
};
struct Library {
    uint32_t tag, version;
    const char *name, *implementor;
    int32_t (*create)(const Uuid*, int32_t, int32_t, Handle*);
    int32_t (*release)(Handle);
    int32_t (*descriptor)(const Uuid*, Descriptor*);
    int32_t (*create_device)(const Uuid*, int32_t, int32_t, int32_t, Handle*);
};
// 6d68... is the authored effect type, 84e6... is its implementation.
constexpr Uuid type{0x6d681b02,0x1074,0x4b54,0xa6f3,{0x62,0x52,0x29,0x05,0x70,0x01}};
constexpr Uuid uuid{0x84e6e970,0x32e5,0x4e51,0x9c20,{0x64,0x70,0x78,0x37,0x37,0x30}};
constexpr uint32_t init=0, set_config=1, reset=2, enable=3, disable=4, set_param=5, get_param=8, get_config=14;
constexpr uint8_t pcm16=1, pcm_float=5, accumulate=2;
} // namespace cardsp::abi
