/* Persistent VST insert. FIR preparation/file IO/free run on the loader thread.
 * Audio owns one shared FFT history and crossfades filters against that history;
 * no audio allocation, file IO, locks or endpoint restart on a preset change.
 */
#include <windows.h>
#include <stdio.h>
#define CDL_LIVE 1
#define VSTPluginMain DynamicsMain
#include "dynamics.c"
#undef VSTPluginMain

#define B 2048
#define N (B*2)
typedef struct { float r, i; } Complex;
typedef struct {
    char magic[8];
    uint32_t version, rate, length, compression, match, generation;
} Header;
typedef struct { Header header; unsigned parts; Complex *h; Upward upward; } Filter;
typedef struct {
    Effect effect, *dynamics;
    unsigned rate, block, size, capacity, slot, fill, fade, fade_length;
    Complex *history, twiddle[N/2], scratch[2][N];
    float previous[2][B], input[4][B], output[4][B], mixed[4][B];
    float first[2][B], second[2][B];
    Filter *current, *next;
    PVOID volatile pending, retired;
    HANDLE stop, thread;
    wchar_t path[32768];
    wchar_t beep_path[32768];
    uint64_t beep_seen;
    volatile LONG beep_pending;
    unsigned beep_sample, beep_length;
    volatile LONG applied;
} LiveState;

/* UI requests are read on the loader, never on the audio callback. A request
 * expires after 500 ms, so restarting an endpoint cannot replay an old click. */
static void poll_beep(LiveState *s) {
    HANDLE file=CreateFileW(s->beep_path,GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,
                           NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
    if(file==INVALID_HANDLE_VALUE)return;
    struct {char magic[8];uint64_t tick;} request;DWORD got;
    int valid=ReadFile(file,&request,sizeof(request),&got,NULL) && got==sizeof(request);
    CloseHandle(file);
    if(!valid || memcmp(request.magic,"CDLBEEP1",8) || request.tick==s->beep_seen)return;
    s->beep_seen=request.tick;
    uint64_t now=GetTickCount64();
    if(request.tick<=now && now-request.tick<=500)InterlockedExchange(&s->beep_pending,1);
}

static void fft(Complex *x, const Complex *twiddle, unsigned n, int inverse) {
    for (unsigned i=1,j=0; i<n; i++) {
        unsigned bit=n>>1;
        for (; j&bit; bit>>=1) j^=bit;
        j^=bit;
        if (i<j) { Complex t=x[i]; x[i]=x[j]; x[j]=t; }
    }
    for (unsigned length=2; length<=n; length<<=1) {
        unsigned half=length>>1, stride=n/length;
        for (unsigned start=0; start<n; start+=length) {
            for (unsigned k=0; k<half; k++) {
                Complex w=twiddle[k*stride], a=x[start+k], z=x[start+k+half];
                if (inverse) w.i=-w.i;
                Complex v={z.r*w.r-z.i*w.i, z.r*w.i+z.i*w.r};
                x[start+k]=(Complex){a.r+v.r,a.i+v.i};
                x[start+k+half]=(Complex){a.r-v.r,a.i-v.i};
            }
        }
    }
    if (inverse) for (unsigned i=0;i<n;i++) { x[i].r/=n; x[i].i/=n; }
}

static void free_filter(Filter *f) { if(f) { free(f->h); free(f); } }

static Filter *load_filter(LiveState *s, const wchar_t *path) {
    HANDLE file=CreateFileW(path,GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,
                           NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
    if(file==INVALID_HANDLE_VALUE) return NULL;
    Header header; DWORD got;
    if(!ReadFile(file,&header,sizeof(header),&got,NULL) || got!=sizeof(header) ||
       memcmp(header.magic,"CDLFIR5",8) || header.version!=2500 || header.rate!=s->rate ||
       !header.length || header.length>s->rate*6 || header.compression>3 || header.match>1) {
        CloseHandle(file); return NULL;
    }
    float *samples=malloc((size_t)header.length*4*sizeof(float));
    DWORD bytes=header.length*4*sizeof(float);
    int valid=samples && ReadFile(file,samples,bytes,&got,NULL) && got==bytes;
    CloseHandle(file);
    if(valid) for(unsigned i=0;i<header.length*4;i++)
        if(!isfinite(samples[i]) || fabsf(samples[i])>128) {valid=0; break;}
    if(!valid) { free(samples); return NULL; }
    Filter *f=calloc(1,sizeof(Filter));
    if(!f) {free(samples);return NULL;}
    f->header=header; f->parts=(header.length+s->block-1)/s->block;
    upward_init(&f->upward,s->rate);
    f->h=calloc((size_t)f->parts*4*s->size,sizeof(Complex));
    if(!f->h) {free(samples);free_filter(f);return NULL;}
    for(unsigned p=0;p<f->parts;p++) for(unsigned c=0;c<4;c++) {
        Complex *h=f->h+((size_t)p*4+c)*s->size;
        for(unsigned k=0;k<s->block && p*s->block+k<header.length;k++) h[k].r=samples[(p*s->block+k)*4+c];
        fft(h,s->twiddle,s->size,0);
    }
    free(samples);return f;
}

static DWORD WINAPI loader(void *ptr) {
    LiveState *s=ptr;
    unsigned generation=s->current ? s->current->header.generation : 0;
    while(WaitForSingleObject(s->stop,75)==WAIT_TIMEOUT) {
        poll_beep(s);
        free_filter(InterlockedExchangePointer(&s->retired,NULL));
        // Reading a complete atomic snapshot can only succeed or keep old audio.
        HANDLE file=CreateFileW(s->path,GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,
                               NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
        if(file==INVALID_HANDLE_VALUE) continue;
        Header header;DWORD got;
        int valid=ReadFile(file,&header,sizeof(header),&got,NULL) && got==sizeof(header);
        CloseHandle(file);
        if(!valid || header.generation==generation) continue;
        Filter *f=load_filter(s,s->path);
        if(f) {
            generation=f->header.generation;
            free_filter(InterlockedExchangePointer(&s->pending,f));
        }
    }
    return 0;
}

static void stop_loader(LiveState *s) {
    if(s->thread) { SetEvent(s->stop); WaitForSingleObject(s->thread,INFINITE);
                    CloseHandle(s->thread);s->thread=NULL; }
}

static void convolve(LiveState *s, Filter *f, float result[2][B]) {
    if(!f) { memcpy(result,s->input,sizeof(float)*2*B);return; }
    memset(s->scratch,0,sizeof(s->scratch));
    for(unsigned p=0;p<f->parts;p++) {
        unsigned index=(s->slot+s->capacity-p)%s->capacity;
        Complex *left=s->history+(size_t)index*2*s->size, *right=left+s->size;
        Complex *ll=f->h+(size_t)p*4*s->size, *rr=ll+s->size, *rl=rr+s->size, *lr=rl+s->size;
        for(unsigned k=0;k<s->size;k++) {
            s->scratch[0][k].r+=left[k].r*ll[k].r-left[k].i*ll[k].i
                               +right[k].r*rl[k].r-right[k].i*rl[k].i;
            s->scratch[0][k].i+=left[k].r*ll[k].i+left[k].i*ll[k].r
                               +right[k].r*rl[k].i+right[k].i*rl[k].r;
            s->scratch[1][k].r+=right[k].r*rr[k].r-right[k].i*rr[k].i
                               +left[k].r*lr[k].r-left[k].i*lr[k].i;
            s->scratch[1][k].i+=right[k].r*rr[k].i+right[k].i*rr[k].r
                               +left[k].r*lr[k].i+left[k].i*lr[k].r;
        }
    }
    for(unsigned c=0;c<2;c++) {
        fft(s->scratch[c],s->twiddle,s->size,1);
        for(unsigned k=0;k<s->block;k++) {
            float v=s->scratch[c][s->block+k].r;
            result[c][k]=v;
        }
    }
    for(unsigned k=0;k<s->block;k++) {
        float gain=upward_gain(&f->upward,f->header.compression,result[0][k],result[1][k]);
        result[0][k]*=gain;result[1][k]*=gain;
    }
}

static void render_block(LiveState *s) {
    if(!s->next && !InterlockedCompareExchangePointer(&s->retired,NULL,NULL)) {
        s->next=InterlockedExchangePointer(&s->pending,NULL);s->fade=0;
    }
    for(unsigned c=0;c<2;c++) {
        Complex *x=s->history+((size_t)s->slot*2+c)*s->size;
        for(unsigned k=0;k<s->block;k++) {x[k]=(Complex){s->previous[c][k],0};
                                  x[s->block+k]=(Complex){s->input[c][k],0};}
        fft(x,s->twiddle,s->size,0);
        memcpy(s->previous[c],s->input[c],sizeof(float)*s->block);
    }
    convolve(s,s->current,s->first);
    if(s->next) convolve(s,s->next,s->second);
    if(s->beep_sample>=s->beep_length && InterlockedExchange(&s->beep_pending,0)) {
        s->beep_sample=0;s->beep_length=(unsigned)(s->rate*.060);
    }
    for(unsigned k=0;k<s->block;k++) {
        float mix=s->next ? fminf(1,(float)(++s->fade)/s->fade_length) : 0;
        // Smoothstep has zero slope at both ends, shared by both channels.
        mix=mix*mix*(3-2*mix);
        float beep=0;
        if(s->beep_sample<s->beep_length) {
            float t=(float)s->beep_sample/s->rate;
            float edge=fminf(1,fminf(t/.004f,(.060f-t)/.004f));
            beep=.063f*edge*sinf(6.283185307179586f*2000*t);
            s->beep_sample++;
        }
        for(unsigned c=0;c<2;c++) {
            s->mixed[c][k]=s->next ? s->first[c][k]*(1-mix)+s->second[c][k]*mix : s->first[c][k];
            // Confirmation sound is outside the FIR, EQ, SFC and compressor.
            // It still shares the final linked overload protection with music.
            s->mixed[c][k]+=beep;
            s->mixed[c+2][k]=s->input[c][k];
        }
    }
    // Keep limiter and matching state across all transitions, including A/B.
    State *d=s->dynamics->object;
    d->match=(s->current && s->current->header.match) || (s->next && s->next->header.match);
    float *input[4],*output[4];
    for(int c=0;c<4;c++) {input[c]=s->mixed[c];output[c]=s->output[c];}
    s->dynamics->processReplacing(s->dynamics,input,output,s->block);
    if(s->next && s->fade>=s->fade_length) {
        InterlockedExchangePointer(&s->retired,s->current);
        s->current=s->next;s->next=NULL;
        InterlockedExchange(&s->applied,s->current->header.generation);
    }
    s->slot=(s->slot+1)%s->capacity;
}

static void live_process(Effect *e,float **input,float **output,int frames) {
    LiveState *s=e->object;
    for(int f=0;f<frames;f++) {
        for(unsigned c=0;c<2;c++) {
            float v=input[c][f];s->input[c][s->fill]=isfinite(v)?v:0;
            output[c][f]=s->output[c][s->fill];
        }
        if(++s->fill==s->block) {render_block(s);s->fill=0;}
    }
}

static intptr_t live_dispatch(Effect *e,int op,int index,intptr_t value,void *ptr,float option) {
    LiveState *s=e->object;
    switch(op) {
    case 0:return 1;
    case 1:
        stop_loader(s);CloseHandle(s->stop);
        free_filter(s->current);free_filter(s->next);
        free_filter(s->pending);free_filter(s->retired);free(s->history);
        s->dynamics->dispatcher(s->dynamics,1,0,0,NULL,0);free(s);return 1;
    case 10: {
        if(!isfinite(option) || option<8000 || option>192000)return 0;
        stop_loader(s);
        s->rate=(unsigned)option;
        s->block=s->rate>=192000?2048:(s->rate>=96000?1024:512);
        s->size=s->block*2;s->capacity=(s->rate*6+s->block-1)/s->block+1;
        for(unsigned i=0;i<s->size/2;i++) {double angle=-6.283185307179586*i/s->size;
            s->twiddle[i]=(Complex){(float)cos(angle),(float)sin(angle)};}
        free(s->history);s->history=calloc((size_t)s->capacity*2*s->size,sizeof(Complex));
        if(!s->history)return 0;
        free_filter(s->current);free_filter(s->next);free_filter(s->pending);free_filter(s->retired);
        s->current=s->next=s->pending=s->retired=NULL;
        memset(s->previous,0,sizeof(s->previous));memset(s->output,0,sizeof(s->output));
        s->beep_sample=s->beep_length=0;InterlockedExchange(&s->beep_pending,0);
        s->fill=s->slot=0;s->fade_length=(unsigned)(s->rate*.120);
        s->dynamics->dispatcher(s->dynamics,10,0,0,NULL,option);
        e->initialDelay=s->block+s->dynamics->initialDelay;
        HMODULE module;
        if(GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                             (LPCWSTR)live_dispatch,&module)) {
            GetModuleFileNameW(module,s->path,32768);
            wchar_t *end=wcsrchr(s->path,L'\\');
            if(end) swprintf(end+1,32768-(end+1-s->path),L"live_%u.bin",s->rate);
            wcscpy(s->beep_path,s->path);
            end=wcsrchr(s->beep_path,L'\\');
            if(end)swprintf(end+1,32768-(end+1-s->beep_path),L"button.bin");
            s->current=load_filter(s,s->path);
        }
        s->applied=s->current?s->current->header.generation:0;return 1;
    }
    case 12:
        if(value && !s->thread) {ResetEvent(s->stop);s->thread=CreateThread(NULL,0,loader,s,0,NULL);}
        else if(!value)stop_loader(s);
        return 1;
    case 26:case 35:case 71:return 1;
    case 45:case 48:if(ptr)strcpy(ptr,"Car DSP Live");return 1;
    case 47:if(ptr)strcpy(ptr,"Car DSP Lab");return 1;
    case 49:return 2600;
    case 58:return 2400;
    default:(void)index;return 0;
    }
}

/* Offline tests use exactly the production loader and audio transition. */
__declspec(dllexport) int CDLLoad(Effect *e,const wchar_t *path) {
    LiveState *s=e->object;Filter *f=load_filter(s,path);
    if(!f)return 0;
    free_filter(InterlockedExchangePointer(&s->retired,NULL));
    free_filter(InterlockedExchangePointer(&s->pending,f));return 1;
}
__declspec(dllexport) unsigned CDLGeneration(Effect *e) {return ((LiveState*)e->object)->applied;}
__declspec(dllexport) void CDLBeep(Effect *e) {
    InterlockedExchange(&((LiveState*)e->object)->beep_pending,1);
}

__declspec(dllexport) Effect *VSTPluginMain(void *host) {
    LiveState *s=calloc(1,sizeof(LiveState));if(!s)return NULL;
    s->dynamics=DynamicsMain(host);s->stop=CreateEventW(NULL,TRUE,FALSE,NULL);
    if(!s->dynamics || !s->stop) {
        if(s->dynamics)s->dynamics->dispatcher(s->dynamics,1,0,0,NULL,0);
        if(s->stop)CloseHandle(s->stop);
        free(s);return NULL;
    }
    Effect *e=&s->effect;e->magic=0x56737450;e->dispatcher=live_dispatch;
    e->process=e->processReplacing=live_process;e->numPrograms=1;
    e->numInputs=e->numOutputs=2;e->flags=16;e->ratio=1;e->object=s;
    e->uniqueID=0x43444c36;e->version=2600;
    if(!live_dispatch(e,10,0,0,NULL,48000)) {live_dispatch(e,1,0,0,NULL,0);return NULL;}
    return e;
}
