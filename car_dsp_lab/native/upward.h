/* Quiet-passage lift, stereo linked. Authored coefficients, not OEM values.
 * No sample waveshaping: loud passages retain unity gain. A noise floor prevents
 * lifting near-silence; slow gain recovery prevents modulation of the waveform. */
typedef struct { float envelope, gain, release, rise; } Upward;
static void upward_init(Upward *s, unsigned rate) {
    s->envelope=0; s->gain=1;
    s->release=expf(-1.0f/(rate*.150f));
    s->rise=-expm1f(-1.0f/(rate*.050f));
}
static float upward_gain(Upward *s, unsigned step, float left, float right) {
    if(!step) {s->envelope=0;s->gain=1;return 1;}
    float peak=fmaxf(fabsf(left),fabsf(right));
    s->envelope=fmaxf(peak,s->envelope*s->release);
    float db=20*log10f(fmaxf(s->envelope,1e-12f));
    const float slopes[4]={0,.25f,.45f,.65f};
    float lift=fminf(3.0f*step,fmaxf(0,(-18-db)*slopes[step]));
    lift*=fminf(1,fmaxf(0,(db+80)/20));
    float target=powf(10,lift/20);
    s->gain=fminf(target,s->gain+s->rise*(target-s->gain));
    return s->gain;
}
