/* Small, independently implemented VST2-compatible stereo dynamics processor.
 * No SDK is required. ABI layout checked against Equalizer APO's VeSTige host.
 * All storage is allocated at construction; process() never allocates or locks.
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "upward.h"

typedef struct Effect Effect;
typedef intptr_t (*Dispatch)(Effect*, int, int, intptr_t, void*, float);
typedef void (*Process)(Effect*, float**, float**, int);
struct Effect {
    int magic;
    Dispatch dispatcher;
    Process process;
    void (*setParameter)(Effect*, int, float);
    float (*getParameter)(Effect*, int);
    int numPrograms, numParams, numInputs, numOutputs, flags;
    void *reserved1, *reserved2;
    int initialDelay, reserved3, reserved4;
    float ratio;
    void *object, *user;
    int32_t uniqueID, version;
    Process processReplacing;
    void *processDoubleReplacing;
    char future[56];
};

#define CAP 8192
typedef struct {
    Effect effect;
    Upward upward;
    float audio[CAP][2], peak[CAP];
    uint64_t indices[CAP], frame;
    unsigned front, count, delay;
    float gain, release, parameter, match, match_gain, match_down, match_up;
    double reference_energy, effect_energy, energy_step;
} State;

static void reset(State *s) {
    memset(s->audio, 0, sizeof(s->audio));
    s->frame = 0; s->front = 0; s->count = 0; s->gain = 1;
    s->reference_energy = s->effect_energy = 0; s->match_gain = 1;
    s->upward.envelope=0; s->upward.gain=1;
}

static void process(Effect *e, float **in, float **out, int frames) {
    State *s = e->object;
    int compression = (int)(s->parameter * 3 + .5f);
    for (int f = 0; f < frames; f++, s->frame++) {
        float x[2], ref[2], p = 0;
        for (int c = 0; c < 2; c++) {
            x[c] = isfinite(in[c][f]) ? in[c][f] : 0;
            ref[c] = isfinite(in[c+2][f]) ? in[c+2][f] : 0;
            out[c+2][f] = ref[c];
        }
        float lift=upward_gain(&s->upward,compression,x[0],x[1]);
        x[0]*=lift; x[1]*=lift;
        if (s->match >= .5f) {
            double reference = ((double)ref[0]*ref[0] + (double)ref[1]*ref[1]) * .5;
            double energy = ((double)x[0]*x[0] + (double)x[1]*x[1]) * .5;
            /* Silence does not pull the gain down or truncate the room tail.
             * Scalar gain is shared by both channels, preserving width.
             * Level matching is slow; the limiter catches transient peaks.
             */
            if (reference > 1e-14) {
                s->reference_energy += s->energy_step * (reference - s->reference_energy);
                s->effect_energy += s->energy_step * (energy - s->effect_energy);
                float target = (float)sqrt(s->reference_energy / fmax(s->effect_energy, 1e-20));
                target = fminf(1.5f, target);
                float step = target < s->match_gain ? s->match_down : s->match_up;
                s->match_gain += step * (target - s->match_gain);
            }
        } else {
#ifdef CDL_LIVE
            /* Smooth the return to dry unity; do not jump at an A/B change. */
            s->match_gain += s->match_up * (1 - s->match_gain);
#else
            s->match_gain = 1;
#endif
        }
        for (int c = 0; c < 2; c++) {
            x[c] *= s->match_gain;
            s->audio[s->frame % CAP][c] = x[c];
            p = fmaxf(p, fabsf(x[c]));
        }
        /* Monotone deque: peak of the delayed output and its future samples. */
        while (s->count && s->indices[s->front] + s->delay < s->frame) {
            s->front = (s->front + 1) % CAP; s->count--;
        }
        while (s->count && s->peak[(s->front + s->count - 1) % CAP] <= p)
            s->count--;
        unsigned tail = (s->front + s->count) % CAP;
        s->peak[tail] = p; s->indices[tail] = s->frame; s->count++;
        float maximum = s->peak[s->front];
        float target = maximum > .94f ? .94f / maximum : 1;
        s->gain = fminf(target, 1 - (1 - s->gain) * s->release);
        for (int c = 0; c < 2; c++) {
            out[c][f] = s->frame < s->delay ? 0 :
                s->audio[(s->frame - s->delay) % CAP][c] * s->gain;
        }
    }
}

static void set_parameter(Effect *e, int i, float value) {
    if (i == 0 && isfinite(value)) ((State*)e->object)->parameter = fminf(1, fmaxf(0, value));
    if (i == 1 && isfinite(value)) ((State*)e->object)->match = value >= .5f;
}
static float get_parameter(Effect *e, int i) {
    return i == 0 ? ((State*)e->object)->parameter : (i == 1 ? ((State*)e->object)->match : 0);
}
static intptr_t dispatch(Effect *e, int op, int index, intptr_t value, void *ptr, float option) {
    State *s = e->object;
    switch (op) {
    case 0: return 1;
    case 1: free(s); return 1;
    case 6: if (ptr) strcpy(ptr, index == 1 ? "on/off" : "step"); return 1;
    case 7: if (ptr) { ((char*)ptr)[0] = '0' + (int)(get_parameter(e, index) * (index == 1 ? 1 : 3) + .5f); ((char*)ptr)[1] = 0; } return 1;
    case 8: if (ptr) strcpy(ptr, index == 1 ? "Match" : "Compress"); return 1;
    case 10:
        if (!isfinite(option) || option < 8000 || option > 384000) return 0;
        s->delay = (unsigned)(option * (512.0 / 48000.0) + .5);
        if (s->delay > CAP - 2) s->delay = CAP - 2;
        e->initialDelay = s->delay;
        s->release = expf(-1 / (option * .080f));
        s->energy_step = -expm1(-1 / (option * .250));
        s->match_down = (float)-expm1(-1 / (option * .040));
        s->match_up = (float)-expm1(-1 / (option * .400));
        upward_init(&s->upward,(unsigned)option);
        reset(s); return 1;
    case 12: if (!value) reset(s); return 1;
    case 26: return 1;
    case 35: return 1;
    case 45: if (ptr) strcpy(ptr, "Car DSP Dynamics"); return 1;
    case 47: if (ptr) strcpy(ptr, "Car DSP Lab"); return 1;
    case 48: if (ptr) strcpy(ptr, "Car DSP Dynamics"); return 1;
    case 49: return 2600;
    case 58: return 2400;
    case 71: return 1;
    default: return 0;
    }
}

__declspec(dllexport) Effect *VSTPluginMain(void *host) {
    (void)host;
    State *s = calloc(1, sizeof(State));
    if (!s) return NULL;
    Effect *e = &s->effect;
    e->magic = 0x56737450; e->dispatcher = dispatch;
    e->process = process; e->processReplacing = process;
    e->setParameter = set_parameter; e->getParameter = get_parameter;
    e->numPrograms = 1; e->numParams = 2; e->numInputs = e->numOutputs = 4;
    e->flags = 16; e->ratio = 1; e->object = s;
    e->uniqueID = 0x43444c33; e->version = 2600;
    dispatch(e, 10, 0, 0, NULL, 48000);
    return e;
}
