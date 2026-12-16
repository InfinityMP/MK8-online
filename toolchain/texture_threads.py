"""Texture lookups that several translation threads may make at once (for parallel translation, MK8_PAR_EXEC).

Everything the draw translation reaches in textures.c (backend creation, change-detected uploads, views, samplers,
dummy images, the deferred-destruction list) keeps shared tables and records into the submission's one upload
command buffer. Parallel translation runs several draws' texture lookups at the same time, so each entry point now
takes one recursive lock first, as does exec.c's texture lookup (the per-frame view memo, the cube fallback).

The lock is taken only while `mk8_tex_threaded` is set: one translation thread behaves and costs as before (a load
and a branch per call). Whoever starts parallel translation sets it before the first worker runs and clears it once
the last has finished (mk8_tex_set_threaded). It is recursive per thread: textures.c's entry points call each other.

Coarse on purpose (one lock around resolution and upload): the first step is a correct parallel path; finer locks
only where a profile shows this one contended.

Not covered here (callers' side): exec.c's other users of vk_upload_cmd() record into the same command buffer and
must hold the lock while they do (MK8_TEX_GUARD() or mk8_tex_enter/mk8_tex_exit). TexBackend fields read in exec.c
outside these functions are not protected. Order-dependent first uses (a texture first rendered to in a later chunk
than one that samples it: gpu_owned, first_render_use, renderer_texture_*_fresh) keep the lock's order, not the
command list's; that needs the serial pre-pass, not a lock.
"""

DECLARATIONS = '''
// MK8 (toolchain/texture_threads.py): textures.c's lock for parallel translation (taken only while threaded)
extern bool mk8_tex_threaded;
int mk8_tex_enter(void);   // 1 when it took the lock (recursive per thread), 0 when not threaded
void mk8_tex_exit(void);
void mk8_tex_set_threaded(bool on);  // only while no other thread is in a texture call
static inline int mk8_tex_guard_enter(void) { return __atomic_load_n(&mk8_tex_threaded, __ATOMIC_ACQUIRE) ? mk8_tex_enter() : 0; }
static inline void mk8_tex_guard_leave(int *taken) { if (*taken) mk8_tex_exit(); }
#define MK8_TEX_GUARD() __attribute__((cleanup(mk8_tex_guard_leave))) int mk8_tex_guard_ = mk8_tex_guard_enter()
'''
VK_H_ANCHOR = 'VkCommandBuffer vk_upload_cmd(void);'

LOCK = '''
// MK8 (toolchain/texture_threads.py)
bool mk8_tex_threaded = false;
static pthread_mutex_t mk8_tex_mutex = PTHREAD_MUTEX_INITIALIZER;
static _Thread_local int mk8_tex_depth;
int mk8_tex_enter(void) {
    if (mk8_tex_depth++ == 0) pthread_mutex_lock(&mk8_tex_mutex);
    return 1;
}
void mk8_tex_exit(void) {
    if (--mk8_tex_depth == 0) pthread_mutex_unlock(&mk8_tex_mutex);
}
void mk8_tex_set_threaded(bool on) { __atomic_store_n(&mk8_tex_threaded, on, __ATOMIC_RELEASE); }
'''
TEXTURES_ANCHOR = '// ================================================================== formats\n'

# textures.c's entry points (non-static definitions), by name
TEXTURE_FUNCTIONS = [
    'renderer_texture_first_write', 'vk_level_change_check', 'renderer_texture_frame_fresh', 'renderer_texture_level_fresh',
    'renderer_texture_mark_presented', 'renderer_texture_presented', 'renderer_texture_scale', 'vk_collect_dead',
    'vk_defer_image', 'vk_defer_view', 'mk8_shadow_array_written', 'mk8_live_textures', 'mk8_texture_age_report',
    'backend_texture_destroyed', 'mk8_textures_release_range', 'vk_textures_reset', 'mk8_bc_backing_format', 'vk_tex',
    'renderer_mark_gpu_owned', 'renderer_is_gpu_owned', 'vk_views_forget', 'vk_image_view', 'vk_view',
    'mk8_shadow_array_prepare', 'vk_shadow_view', 'vk_is_color_dummy_view', 'vk_dummy_view', 'vk_shadow_dummy_view',
    'vk_shadow_default_sampler', 'vk_sampler', 'vk_default_sampler', 'mk8_unlisted_images', 'mk8_textures_retire_tick',
]
# exec.c: the texture lookup (view memo, cube fallback). (The transient ring the uploads take their staging from is
# thread-safe on its own: toolchain/transient_threads.py.)
EXEC_FUNCTIONS = ['mk8_tex_entry', 'resolved_texture_info']

GUARD = ' MK8_TEX_GUARD();'


def guard_functions(text, names, file, allow_static):
    import re
    for name in names:
        prefix = r'(?:static )?' if allow_static else r'(?!static )'
        pattern = re.compile(r'^' + prefix + r'[A-Za-z_][^\n;(]*\b' + re.escape(name) + r'\([^)]*\) \{', re.M)
        found = pattern.findall(text)
        if len(found) != 1:
            raise ValueError(f'{file}: {name} definition not found once ({len(found)})')
        match = pattern.search(text)
        text = text[:match.end()] + GUARD + text[match.end():]
    return text


def replace_once(text, old, new, file):
    if text.count(old) != 1:
        raise ValueError(f'{file}: anchor changed: {old[:80]}')
    return text.replace(old, new)


def prepare(runtime):
    vulkan = runtime/'nvn/vulkan'
    vk_h = vulkan/'vk.h'
    text = vk_h.read_text(encoding='utf-8')
    if 'mk8_tex_threaded' not in text:
        text = replace_once(text, VK_H_ANCHOR, VK_H_ANCHOR + DECLARATIONS, 'vk.h')
        vk_h.write_text(text, encoding='utf-8')

    textures = vulkan/'textures.c'
    text = textures.read_text(encoding='utf-8')
    if 'bool mk8_tex_threaded = false;' not in text:
        text = replace_once(text, TEXTURES_ANCHOR, LOCK + '\n' + TEXTURES_ANCHOR, 'textures.c')
        text = guard_functions(text, TEXTURE_FUNCTIONS, 'textures.c', allow_static=False)
        textures.write_text(text, encoding='utf-8')

    exec_c = vulkan/'exec.c'
    text = exec_c.read_text(encoding='utf-8')
    # (px_tex_fast.py, applied later, takes these two guards off again: then this has been applied too)
    if 'mk8_tex_entry(NvnDescPool *p, uint32_t tic, int type) {' + GUARD not in text and 'toolchain/px_tex_fast.py' not in text:
        text = guard_functions(text, EXEC_FUNCTIONS, 'exec.c', allow_static=True)
        exec_c.write_text(text, encoding='utf-8')
