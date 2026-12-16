"""Texture lookups without the texture lock on repeat uses within a frame (parallel translation, MK8_PX_RUN).

texture_threads.py guards exec.c's whole texture lookup with textures.c's one lock. With four chunk threads every
draw's textures queued on it: the race frame's chunks took ~11 ms each instead of ~3 (profile: futex wake/wait in
mk8_tex_enter/leave). The textures.c entry points the lookup calls keep their own guards, so the outer guard only
serialized; it goes. mk8_tex_entry keeps the lock only for its cube fallback.

The per-thread view memo already skips vk_view on repeat uses in a frame; during a parallel phase a hit now also
skips vk_tex (the upload check: guest memory does not change while one command list is translated, and this thread
already checked the texture this frame) and takes the scale from the memo, so a hit takes no lock at all. Outside a
phase nothing changes. Applied after texture_threads.py.
"""

def _rep(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'px_tex_fast: anchor changed: {old[:90]}')
    return text.replace(old, new)


def prepare(runtime):
    exec_c = runtime/'nvn/vulkan/exec.c'
    text = exec_c.read_text(encoding='utf-8')
    if 'px_tex_fast.py' in text:
        return
    # no outer lock: the textures.c functions called inside take it themselves
    text = _rep(text, 'VkImageView prepared_depth) { MK8_TEX_GUARD();', 'VkImageView prepared_depth) {  // MK8 (toolchain/px_tex_fast.py): no outer lock')
    text = _rep(text, 'static const NvnTexEntry *mk8_tex_entry(NvnDescPool *p, uint32_t tic, int type) { MK8_TEX_GUARD();',
                'static const NvnTexEntry *mk8_tex_entry(NvnDescPool *p, uint32_t tic, int type) {  // MK8 (px_tex_fast.py)')
    text = _rep(text, '    const NvnTexEntry *cube = mk8_texpool_cube(p, tic);\n',
                '    MK8_TEX_GUARD();  // MK8 (toolchain/px_tex_fast.py): only the cube fallback\n    const NvnTexEntry *cube = mk8_texpool_cube(p, tic);\n')
    # memo carries the scale; a hit in a phase skips vk_tex and the scale lookup
    text = _rep(text, 'uint8_t type, has_view; VkImageView view; } memo[4096];', 'uint8_t type, has_view; VkImageView view; float sc0, sc1; } memo[4096];')
    text = _rep(text, '            if (prepared_depth) {\n                view = prepared_depth;',
                '            bool px_hit = false; float *px_msc = NULL;  // MK8 (toolchain/px_tex_fast.py)\n'
                '            if (prepared_depth) {\n                view = prepared_depth;')
    text = _rep(text, '            if (cached) vk_tex(naliases ? alias_read(e->tex) : e->tex, false);\n',
                '            px_msc = &memo[ms].sc0;\n            px_hit = cached && __atomic_load_n(&mk8_tex_threaded, __ATOMIC_ACQUIRE) && !naliases;  // MK8 (toolchain/px_tex_fast.py)\n'
                '            if (cached && !px_hit) vk_tex(naliases ? alias_read(e->tex) : e->tex, false);\n')
    text = _rep(text, '            renderer_texture_scale(e->tex, &sc[0], &sc[1]);\n',
                '            if (px_hit) { sc[0] = px_msc[0]; sc[1] = px_msc[1]; }  // MK8 (toolchain/px_tex_fast.py)\n'
                '            else { renderer_texture_scale(e->tex, &sc[0], &sc[1]); if (px_msc) { px_msc[0] = sc[0]; px_msc[1] = sc[1]; } }\n')
    # the guest heap's buffer: fixed while a phase runs (a growing import keeps the frame serial, mk8px_tls_safe)
    text = _rep(text, 'static VkDescriptorBufferInfo gmem_info(void) {\n    MK8PX_SHARED();',
                'static VkDescriptorBufferInfo gmem_info(void) {\n'
                '    if (gmem_buf && mk8px_phase_now()) return (VkDescriptorBufferInfo){gmem_buf, 0, gmem_size};  // MK8 (px_tex_fast.py): no lock\n'
                '    MK8PX_SHARED();')
    exec_c.write_text(text, encoding='utf-8')
