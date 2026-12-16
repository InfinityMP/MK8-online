// Optional USB actuator output for issue #365. RenHDrum 0.8.0 C ABI (Three-Dola).
// Windows provides an independent audio endpoint for each wired DualSense.
#ifdef _WIN32
#define COBJMACROS
#include <windows.h>
#include <cfgmgr32.h>
#include <initguid.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <stdint.h>
#include <stdio.h>
#include <math.h>
#include "dualsense_usb.h"

typedef struct {
    HMODULE library;
    void *(*create)(int32_t, bool);
    void (*destroy)(void *);
    int32_t (*speaker)(void *, int32_t);
    int32_t (*target)(void *, float, float, float, float, float, float, float, float);
    int32_t (*fill)(void *, float *, size_t);
} RenApi;

// Only use the absolute path supplied and held open by the game supervisor.
// Never load a leftover copy from the build, working directory or PATH.
static bool load_core(RenApi *api) {
    WCHAR path[32768];
    DWORD n = GetEnvironmentVariableW(L"MK8_RENHDRUM_DLL", path, ARRAYSIZE(path));
    if (n < 4 || n >= ARRAYSIZE(path) ||
        !((path[1] == L':' && path[2] == L'\\') || (path[0] == L'\\' && path[1] == L'\\'))) return false;
    HMODULE dll = LoadLibraryExW(path, NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!dll) return false;
    uint32_t (*version)(void) = (void *)GetProcAddress(dll, "renhdrum_version");
    api->create = (void *)GetProcAddress(dll, "renhdrum_dualsense_dsp_create");
    api->destroy = (void *)GetProcAddress(dll, "renhdrum_dualsense_dsp_destroy");
    api->target = (void *)GetProcAddress(dll, "renhdrum_dualsense_dsp_set_target");
    api->speaker = (void *)GetProcAddress(dll, "renhdrum_dualsense_dsp_set_speaker");
    api->fill = (void *)GetProcAddress(dll, "renhdrum_dualsense_dsp_fill_f32");
    if (!version || version() != 0x000800 || !api->create || !api->destroy ||
        !api->target || !api->speaker || !api->fill) {
        FreeLibrary(dll);
        return false;
    }
    api->library = dll;
    return true;
}

static const DEVPROPKEY instance_key = {{0x78c34fc8,0x104a,0x4aca,{0x9e,0xa4,0x52,0x4d,0x52,0x99,0x6e,0x57}},256};
static const DEVPROPKEY container_key = {{0x8c7ed206,0x3f8a,0x4827,{0xb3,0xab,0xae,0x9e,0x1f,0xae,0xfc,0x6c}},2};

// Match the HID and audio interfaces by Windows container ID, never by display name or list order.
static bool hid_container(const WCHAR *path, GUID *id) {
    WCHAR instance[MAX_DEVICE_ID_LEN];
    DEVPROPTYPE type;
    DEVINST node;
    ULONG size = sizeof instance;
    if (CM_Get_Device_Interface_PropertyW(path, &instance_key, &type, (BYTE *)instance, &size, 0) != CR_SUCCESS ||
        type != DEVPROP_TYPE_STRING || CM_Locate_DevNodeW(&node, instance, 0) != CR_SUCCESS) return false;
    size = sizeof *id;
    return CM_Get_DevNode_PropertyW(node, &container_key, &type, (BYTE *)id, &size, 0) == CR_SUCCESS &&
           type == DEVPROP_TYPE_GUID && size == sizeof *id && memcmp(id, &(GUID){0}, sizeof *id) != 0;
}

static bool same_pad(IMMDevice *endpoint, const GUID *id) {
    IPropertyStore *store = NULL;
    if (FAILED(IMMDevice_OpenPropertyStore(endpoint, STGM_READ, &store))) return false;
    PROPVARIANT value = {0};
    PROPERTYKEY key = {container_key.fmtid, container_key.pid};
    bool match = SUCCEEDED(IPropertyStore_GetValue(store, &key, &value)) &&
                 value.vt == VT_CLSID && value.puuid && IsEqualGUID(value.puuid, id);
    PropVariantClear(&value);
    IPropertyStore_Release(store);
    return match;
}

typedef struct {
    IAudioClient *client;
    IAudioRenderClient *render;
    UINT32 capacity;
} Audio;

static void close_audio(Audio *a) {
    if (a->client) IAudioClient_Stop(a->client);
    if (a->render) IAudioRenderClient_Release(a->render);
    if (a->client) IAudioClient_Release(a->client);
    *a = (Audio){0};
}

static bool quad_float(const WAVEFORMATEX *fmt) {
    if (fmt->nChannels != 4 || fmt->nSamplesPerSec != 48000 || fmt->nBlockAlign != 16 ||
        fmt->wBitsPerSample != 32) return false;
    if (fmt->wFormatTag == WAVE_FORMAT_IEEE_FLOAT) return true;
    if (fmt->wFormatTag != WAVE_FORMAT_EXTENSIBLE || fmt->cbSize < 22) return false;
    const WAVEFORMATEXTENSIBLE *ext = (const WAVEFORMATEXTENSIBLE *)fmt;
    static const GUID ieee = {3,0,0x10,{0x80,0,0,0xaa,0,0x38,0x9b,0x71}};
    return IsEqualGUID(&ext->SubFormat, &ieee);
}

static bool start_audio(Audio *a, IMMDevice *dev) {
    WAVEFORMATEX *fmt = NULL;
    if (FAILED(IMMDevice_Activate(dev, &IID_IAudioClient, CLSCTX_ALL, NULL, (void **)&a->client))) return false;
    bool ok = SUCCEEDED(IAudioClient_GetMixFormat(a->client, &fmt)) && quad_float(fmt) &&
        SUCCEEDED(IAudioClient_Initialize(a->client, AUDCLNT_SHAREMODE_SHARED, 0, 200000, 0, fmt, NULL)) &&
        SUCCEEDED(IAudioClient_GetBufferSize(a->client, &a->capacity)) && a->capacity &&
        SUCCEEDED(IAudioClient_GetService(a->client, &IID_IAudioRenderClient, (void **)&a->render)) &&
        SUCCEEDED(IAudioClient_Start(a->client));
    CoTaskMemFree(fmt);
    if (!ok) close_audio(a);
    return ok;
}

static bool open_audio(Audio *a, const GUID *id) {
    IMMDeviceEnumerator *enumerator = NULL;
    IMMDeviceCollection *devices = NULL;
    if (FAILED(CoCreateInstance(&CLSID_MMDeviceEnumerator, NULL, CLSCTX_ALL,
                                &IID_IMMDeviceEnumerator, (void **)&enumerator))) return false;
    UINT count = 0;
    if (SUCCEEDED(IMMDeviceEnumerator_EnumAudioEndpoints(enumerator, eRender, DEVICE_STATE_ACTIVE, &devices))) {
        IMMDeviceCollection_GetCount(devices, &count);
        for (UINT i = 0; i < count && !a->render; ++i) {
            IMMDevice *dev = NULL;
            if (FAILED(IMMDeviceCollection_Item(devices, i, &dev))) continue;
            if (same_pad(dev, id)) start_audio(a, dev);
            IMMDevice_Release(dev);
        }
        IMMDeviceCollection_Release(devices);
    }
    IMMDeviceEnumerator_Release(enumerator);
    return a->render != NULL;
}

typedef struct {
    float bands[8];
    int percent;
    ULONGLONG until;
    unsigned reset;
} Target;

struct Mk8DualSense {
    WCHAR path[1024];
    SRWLOCK lock;
    Target target;
    bool ready, closing;
    HANDLE wake;
    LONG refs;
};

static volatile LONG exiting, workers;

static void release_pad(Mk8DualSense *pad) {
    if (!InterlockedDecrement(&pad->refs)) {
        CloseHandle(pad->wake);
        free(pad);
    }
}

typedef struct {
    void *handle;
    unsigned reset;
    float last[8];
} Synth;

static void silence(const RenApi *api, Synth *s) {
    if (s->handle) api->destroy(s->handle);
    *s = (Synth){0};
}

static bool synthesize(const RenApi *api, Synth *s, const Target *t, float *out, UINT32 frames) {
    // Drop the envelope on hard stops. Never let a paused effect leak into a later race.
    if (!t->percent || GetTickCount64() >= t->until) {
        silence(api, s);
        memset(out, 0, frames * 4 * sizeof(float));
        return true;
    }
    const float *b = t->bands;
    bool fresh = !s->handle || s->reset != t->reset;
    if (fresh) {
        silence(api, s);
        // The core clamps volume to 10..100. Use unity gain and apply the MK8 slider
        // once to the final actuator signal, including the 1..9% range.
        s->handle = api->create(100, true);
        if (!s->handle || api->speaker(s->handle, 0) != 0) goto fail;
        s->reset = t->reset;
    }
    if (fresh || memcmp(s->last, b, sizeof s->last)) {
        if (api->target(s->handle, b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7]) != 0) goto fail;
        memcpy(s->last, b, sizeof s->last);
    }
    if (api->fill(s->handle, out, frames) != 0) goto fail;
    for (UINT32 i = 0; i < frames; ++i) {
        out[4*i] = out[4*i+1] = 0; // No speaker or headphone output.
        for (int c = 2; c <= 3; ++c) {
            float v = out[4*i+c];
            if (!isfinite(v) || fabsf(v) > 1.0f) goto fail;
            out[4*i+c] = v * (t->percent / 100.0f);
        }
    }
    return true;
fail:
    memset(out, 0, frames * 4 * sizeof(float));
    return false;
}

static bool render(Audio *a, const RenApi *api, Synth *s, const Target *t) {
    UINT32 pending;
    if (FAILED(IAudioClient_GetCurrentPadding(a->client, &pending)) || pending > a->capacity) return false;
    UINT32 frames = a->capacity - pending;
    if (!frames) return true;
    BYTE *data = NULL;
    if (FAILED(IAudioRenderClient_GetBuffer(a->render, frames, &data))) return false;
    bool ok = synthesize(api, s, t, (float *)data, frames);
    return SUCCEEDED(IAudioRenderClient_ReleaseBuffer(a->render, frames, ok ? 0 : AUDCLNT_BUFFERFLAGS_SILENT)) && ok;
}

// This worker owns all slow operations. No driver or DLL calls under the game's joystick lock.
static DWORD WINAPI ds_worker(void *arg) {
    Mk8DualSense *pad = arg;
    RenApi api = {0};
    Audio audio = {0};
    Synth synth = {0};
    GUID id;
    HRESULT com = CoInitializeEx(NULL, COINIT_MULTITHREADED);
    if (FAILED(com) || !hid_container(pad->path, &id) || !load_core(&api)) {
        fprintf(stderr, "[RenHDrum] No matching HID container or compatible 0.8.0 DLL; using SDL.\n");
        goto done;
    }
    for (unsigned attempt = 0; ; ++attempt) {
        AcquireSRWLockShared(&pad->lock);
        bool quit = pad->closing || InterlockedCompareExchange(&exiting, 0, 0);
        Target t = pad->target;
        ReleaseSRWLockShared(&pad->lock);
        if (quit) break;
        if (!audio.client) {
            if (!open_audio(&audio, &id)) {
                if (!attempt) fprintf(stderr, "[RenHDrum] Waiting for matching 4-channel USB audio; using SDL.\n");
                WaitForSingleObject(pad->wake, attempt < 8 ? 400 : 3000);
                continue;
            }
            fprintf(stderr, "[RenHDrum] DualSense USB ready (4 channels, 48 kHz).\n");
            AcquireSRWLockExclusive(&pad->lock);
            pad->ready = true;
            ReleaseSRWLockExclusive(&pad->lock);
            continue;
        }
        if (!render(&audio, &api, &synth, &t)) {
            AcquireSRWLockExclusive(&pad->lock);
            pad->ready = false;
            pad->target.until = 0;
            ReleaseSRWLockExclusive(&pad->lock);
            fprintf(stderr, "[RenHDrum] Audio or DSP failure; using SDL.\n");
            silence(&api, &synth);
            close_audio(&audio);
            WaitForSingleObject(pad->wake, 2000);
            continue;
        }
        WaitForSingleObject(pad->wake, 4);
    }
done:
    close_audio(&audio);
    silence(&api, &synth);
    if (api.library) FreeLibrary(api.library);
    if (SUCCEEDED(com)) CoUninitialize();
    release_pad(pad);
    InterlockedDecrement(&workers);
    return 0;
}

Mk8DualSense *mk8_ds_open(const char *path) {
    if (!path || !*path || InterlockedCompareExchange(&exiting, 0, 0)) return NULL;
    if (!GetEnvironmentVariableW(L"MK8_RENHDRUM_DLL", NULL, 0)) {
        const char *why = getenv("MK8_RENHDRUM_FAILED") ? "Download or verification failed" : "Quit to Desktop and reopen via launcher to install";
        fprintf(stderr, "[RenHDrum] %s; using SDL.\n", why);
        return NULL;
    }
    Mk8DualSense *pad = calloc(1, sizeof *pad);
    if (!pad) return NULL;
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, pad->path, ARRAYSIZE(pad->path)) ||
        !(pad->wake = CreateEventW(NULL, FALSE, FALSE, NULL))) {
        free(pad);
        return NULL;
    }
    pad->refs = 2;
    InterlockedIncrement(&workers);
    HANDLE thread = CreateThread(NULL, 0, ds_worker, pad, 0, NULL);
    if (!thread) {
        InterlockedDecrement(&workers);
        CloseHandle(pad->wake);
        free(pad);
        return NULL;
    }
    CloseHandle(thread);
    return pad;
}

bool mk8_ds_submit(Mk8DualSense *pad, const float target[8], int percent) {
    if (!pad || percent <= 0 || percent > 100) return false;
    AcquireSRWLockExclusive(&pad->lock);
    bool ready = pad->ready && !pad->closing;
    for (unsigned i = 0; i < 8; ++i) {
        if (!isfinite(target[i])) ready = false;
    }
    if (!ready) pad->target.until = 0;
    if (ready) {
        memcpy(pad->target.bands, target, sizeof pad->target.bands);
        pad->target.percent = percent;
        pad->target.until = GetTickCount64() + 250;
    }
    ReleaseSRWLockExclusive(&pad->lock);
    return ready;
}

void mk8_ds_stop(Mk8DualSense *pad) {
    if (!pad) return;
    AcquireSRWLockExclusive(&pad->lock);
    pad->target.until = 0;
    ++pad->target.reset;
    ReleaseSRWLockExclusive(&pad->lock);
}

void mk8_ds_close(Mk8DualSense *pad) {
    if (!pad) return;
    AcquireSRWLockExclusive(&pad->lock);
    pad->closing = true;
    ReleaseSRWLockExclusive(&pad->lock);
    SetEvent(pad->wake);
    release_pad(pad);
}

void mk8_ds_shutdown(void) {
    InterlockedExchange(&exiting, 1);
    ULONGLONG until = GetTickCount64() + 100;
    while (InterlockedCompareExchange(&workers, 0, 0) && GetTickCount64() < until) Sleep(1);
}
#endif
