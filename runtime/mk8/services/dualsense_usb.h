#pragma once
#include <stdbool.h>

// One output per assigned pad. Only the worker touches COM and the optional DSP.
typedef struct Mk8DualSense Mk8DualSense;
Mk8DualSense *mk8_ds_open(const char *hid_path);
bool mk8_ds_submit(Mk8DualSense *pad, const float target[8], int percent);
void mk8_ds_stop(Mk8DualSense *pad);
void mk8_ds_close(Mk8DualSense *pad);
void mk8_ds_shutdown(void);
