"""Eight-player races: Vulkan commands recorded on several threads (runtime/mk8/graphics/parallel_record.inc).

vk.h maps every vkCmd* function the runtime calls to an mk8r_vkCmd* wrapper (C files only; the ImGui glue is C++ and
gets real command buffers). A wrapper given the placeholder main command buffer copies the call into the current
stream segment; worker threads replay closed segments. The wrappers, record layouts and the replay are generated here
from the table below. vkCmdBindDescriptorSets is written by hand in the .inc: in a stream, stage_set's descriptor sets
are made by the replaying worker (deferred descriptor sets, MK8_DEFER_SETS) and its binds name them by position.

Each parameter after the command buffer is one of:
  'T'           a value
  'T*n:aK'      const T * with as many elements as parameter K (0-based, after the command buffer)
  'T*1'         const T * to one element
  'blob:aK'     const void * of parameter K bytes
  'f4'          const float[4]
  'ri' / 'dep'  const VkRenderingInfo * / const VkDependencyInfo *, copied with what they point to
"""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]

# (name, fetched at device creation (vk.h vkl_*), counts as a draw, parameters)
OPS = [
    ('BindPipeline', False, False, ['VkPipelineBindPoint', 'VkPipeline']),
    ('BindDescriptorSets', False, False, ['VkPipelineBindPoint', 'VkPipelineLayout', 'uint32_t', 'uint32_t',
                                          'VkDescriptorSet*n:a3', 'uint32_t', 'uint32_t*n:a5']),
    ('BindVertexBuffers', False, False, ['uint32_t', 'uint32_t', 'VkBuffer*n:a1', 'VkDeviceSize*n:a1']),
    ('BindIndexBuffer', False, False, ['VkBuffer', 'VkDeviceSize', 'VkIndexType']),
    ('Draw', False, True, ['uint32_t', 'uint32_t', 'uint32_t', 'uint32_t']),
    ('DrawIndexed', False, True, ['uint32_t', 'uint32_t', 'uint32_t', 'int32_t', 'uint32_t']),
    ('Dispatch', False, True, ['uint32_t', 'uint32_t', 'uint32_t']),
    ('SetViewport', False, False, ['uint32_t', 'uint32_t', 'VkViewport*n:a1']),
    ('SetScissor', False, False, ['uint32_t', 'uint32_t', 'VkRect2D*n:a1']),
    ('SetBlendConstants', False, False, ['f4']),
    ('SetDepthBias', False, False, ['float', 'float', 'float']),
    ('SetStencilCompareMask', False, False, ['VkStencilFaceFlags', 'uint32_t']),
    ('SetStencilWriteMask', False, False, ['VkStencilFaceFlags', 'uint32_t']),
    ('SetStencilReference', False, False, ['VkStencilFaceFlags', 'uint32_t']),
    ('SetStencilTestEnable', True, False, ['VkBool32']),
    ('SetStencilOp', True, False, ['VkStencilFaceFlags', 'VkStencilOp', 'VkStencilOp', 'VkStencilOp', 'VkCompareOp']),
    ('SetDepthTestEnable', True, False, ['VkBool32']),
    ('SetDepthWriteEnable', True, False, ['VkBool32']),
    ('SetDepthCompareOp', True, False, ['VkCompareOp']),
    ('SetDepthBiasEnable', True, False, ['VkBool32']),
    ('SetCullMode', True, False, ['VkCullModeFlags']),
    ('SetFrontFace', True, False, ['VkFrontFace']),
    ('SetPrimitiveTopology', True, False, ['VkPrimitiveTopology']),
    ('SetPrimitiveRestartEnable', True, False, ['VkBool32']),
    ('PushConstants', False, False, ['VkPipelineLayout', 'VkShaderStageFlags', 'uint32_t', 'uint32_t', 'blob:a3']),
    ('PipelineBarrier2', True, False, ['dep']),
    ('BeginRendering', True, False, ['ri']),
    ('EndRendering', True, False, []),
    ('WriteTimestamp2', True, False, ['VkPipelineStageFlags2', 'VkQueryPool', 'uint32_t']),
    ('ResetQueryPool', False, False, ['VkQueryPool', 'uint32_t', 'uint32_t']),
    ('BeginQuery', False, False, ['VkQueryPool', 'uint32_t', 'VkQueryControlFlags']),
    ('EndQuery', False, False, ['VkQueryPool', 'uint32_t']),
    ('CopyQueryPoolResults', False, False, ['VkQueryPool', 'uint32_t', 'uint32_t', 'VkBuffer', 'VkDeviceSize',
                                            'VkDeviceSize', 'VkQueryResultFlags']),
    ('CopyImageToBuffer', False, False, ['VkImage', 'VkImageLayout', 'VkBuffer', 'uint32_t', 'VkBufferImageCopy*n:a3']),
    ('CopyBufferToImage', False, False, ['VkBuffer', 'VkImage', 'VkImageLayout', 'uint32_t', 'VkBufferImageCopy*n:a3']),
    ('CopyImage', False, False, ['VkImage', 'VkImageLayout', 'VkImage', 'VkImageLayout', 'uint32_t', 'VkImageCopy*n:a4']),
    ('CopyBuffer', False, False, ['VkBuffer', 'VkBuffer', 'uint32_t', 'VkBufferCopy*n:a2']),
    ('ClearDepthStencilImage', False, False, ['VkImage', 'VkImageLayout', 'VkClearDepthStencilValue*1', 'uint32_t',
                                              'VkImageSubresourceRange*n:a3']),
    ('ClearColorImage', False, False, ['VkImage', 'VkImageLayout', 'VkClearColorValue*1', 'uint32_t',
                                       'VkImageSubresourceRange*n:a3']),
    ('BlitImage', False, False, ['VkImage', 'VkImageLayout', 'VkImage', 'VkImageLayout', 'uint32_t', 'VkImageBlit*n:a4',
                                 'VkFilter']),
    ('ResolveImage', False, False, ['VkImage', 'VkImageLayout', 'VkImage', 'VkImageLayout', 'uint32_t',
                                    'VkImageResolve*n:a4']),
    ('ClearAttachments', False, False, ['uint32_t', 'VkClearAttachment*n:a0', 'uint32_t', 'VkClearRect*n:a2']),
]
# Written by hand in parallel_record.inc (its bind substitutes deferred descriptor sets): header mapping only.
CUSTOM = {'BindDescriptorSets'}


def param(spec, i):
    """(declaration in the wrapper, field in the record, statement copying it into the record r)."""
    a = f'a{i}'
    if spec == 'f4':
        return f'const float {a}[4]', f'float {a}[4];', f'memcpy(r->{a}, {a}, sizeof r->{a});'
    if spec == 'ri':
        return f'const VkRenderingInfo *{a}', f'const VkRenderingInfo *{a};', f'r->{a} = mk8r_copy_rendering({a});'
    if spec == 'dep':
        return f'const VkDependencyInfo *{a}', f'const VkDependencyInfo *{a};', f'r->{a} = mk8r_copy_dependency({a});'
    if spec.startswith('blob:'):
        n = spec.split(':a')[1]
        return f'const void *{a}', f'const void *{a};', f'r->{a} = mk8r_copy({a}, a{n});'
    if '*n:a' in spec:
        t, n = spec.split('*n:a')
        return f'const {t} *{a}', f'const {t} *{a};', f'r->{a} = mk8r_copy({a}, (size_t)a{n} * sizeof *{a});'
    if spec.endswith('*1'):
        t = spec[:-2]
        return f'const {t} *{a}', f'const {t} *{a};', f'r->{a} = mk8r_copy({a}, sizeof *{a});'
    return f'{spec} {a}', f'{spec} {a};', f'r->{a} = {a};'


def real(name, late):
    return f'vkl_Cmd{name}' if late else f'(vkCmd{name})'


def header():
    """vk.h: the wrappers' declarations and the names mapped to them (C only)."""
    lines = ['', '// MK8 (toolchain/parallel_record.py): vkCmd* calls go through the parallel recorder (exec.c) in C files',
             '#if !defined(__cplusplus)']
    for name, late, _, params in OPS:
        decl = ', '.join(['VkCommandBuffer cb'] + [param(p, i)[0] for i, p in enumerate(params)])
        lines.append(f'void mk8r_vkCmd{name}({decl});')
        if late:
            lines.append(f'#undef vkCmd{name}')
        lines.append(f'#define vkCmd{name}(...) mk8r_vkCmd{name}(__VA_ARGS__)')
    lines.append('#endif')
    return '\n'.join(lines) + '\n'


def body():
    """exec.c: record layouts, wrappers and the replay."""
    out = ['// Generated by toolchain/parallel_record.py.', 'enum {']
    out += [f'    MK8R_OP_{name} = {k + 1},' for k, (name, _, _, _) in enumerate(OPS)]
    out.append('};')
    for name, late, draw, params in OPS:
        if name in CUSTOM:
            continue
        fields = ' '.join(param(p, i)[1] for i, p in enumerate(params)) or 'char unused;'
        out.append(f'typedef struct {{ {fields} }} Mk8r_{name};')
        decl = ', '.join(['VkCommandBuffer cb'] + [param(p, i)[0] for i, p in enumerate(params)])
        args = ', '.join(['cb'] + [f'a{i}' for i in range(len(params))])
        out.append(f'void mk8r_vkCmd{name}({decl}) {{')
        out.append(f'    if (!mk8r_streamed(&cb)) {{ {real(name, late)}({args}); return; }}')
        out.append(f'    Mk8r_{name} *r = mk8r_alloc(MK8R_OP_{name}, sizeof *r);')
        out += [f'    {param(p, i)[2]}' for i, p in enumerate(params)]
        if not params:
            out.append('    (void)r;')
        if draw:
            out.append('    mk8r_cur->ndraws++;')
        out.append('}')
    out.append('static void mk8r_replay_stream(VkCommandBuffer cb, const Mk8rSeg *g, int w) {')
    out.append('    for (const Mk8rBlk *b = g->first; b; b = b->next)')
    out.append('        for (uint32_t off = 0; off < b->used;) {')
    out.append('            const Mk8rHdr *h = (const Mk8rHdr *)(b->data + off);')
    out.append('            const void *p = h + 1;')
    out.append('            off += h->size;')
    out.append('            switch (h->op) {')
    out.append('            case 0: break;')
    out.append('            case MK8R_OP_SET: mk8r_set_make(*(Mk8rSet *const *)p, g->slot, w); break;')
    out.append('            case MK8R_OP_BINDSETS: mk8r_replay_bindsets(cb, p); break;')
    for name, late, _, params in OPS:
        if name in CUSTOM:
            continue
        args = ', '.join(['cb'] + [f'r->a{i}' for i in range(len(params))])
        use = f'const Mk8r_{name} *r = p; ' if params else ''
        out.append(f'            case MK8R_OP_{name}: {{ {use}{real(name, late)}({args}); break; }}')
    out.append('            default: FATAL("[mk8] parallel record: bad op %u\\n", h->op);')
    out.append('            }')
    out.append('        }')
    out.append('}')
    return '\n'.join(out) + '\n'


VKH_ANCHOR = '#define vkGetBufferDeviceAddress vkl_GetBufferDeviceAddress\n'

INCLUDE_ANCHOR = 'static Sub *sub(void) {\n'

RESET_OLD = '''        s->main_begun = s->upload_begun = false;
    }
    return s;
'''
RESET_NEW = '''        mk8r_slot_reset(cur_sub);  // MK8 (toolchain/parallel_record.py)
        s->main_begun = s->upload_begun = false;
    }
    return s;
'''

BEGIN_OLD = '''        begin_cb(&s->main, &s->main_begun);
        ss_forget();  // (a new command buffer starts with no state)
'''
BEGIN_NEW = '''        if (mk8r_on()) mk8r_begin_main(s);  // MK8 (toolchain/parallel_record.py): a recorded stream
        else begin_cb(&s->main, &s->main_begun);
        ss_forget();  // (a new command buffer starts with no state)
'''

RETURN_OLD = '    return s->main;\n}\n'
RETURN_NEW = '    return mk8r_state > 0 ? mk8r_main(s) : s->main;  // MK8 (toolchain/parallel_record.py)\n}\n'

CBS_OLD = '    VkCommandBufferSubmitInfo cbs[2];\n'
CBS_NEW = '    VkCommandBufferSubmitInfo cbs[2 + MK8R_MAXSEG];  // MK8 (toolchain/parallel_record.py): the segments\n'

END_OLD = '''    VK_CHECK(vkEndCommandBuffer(s->main));
    cbs[n++] = (VkCommandBufferSubmitInfo){.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_SUBMIT_INFO, .commandBuffer = s->main};
'''
END_NEW = '''    bool mk8r_queued = false;  // MK8 (toolchain/parallel_record.py): segments; the submission thread
    if (mk8r_state > 0 && !wait && !signal && mk8r_submit_async(cbs, n)) mk8r_queued = true;
    else if (mk8r_state > 0) n = mk8r_finish(cbs, n);
    else {
        VK_CHECK(vkEndCommandBuffer(s->main));
        cbs[n++] = (VkCommandBufferSubmitInfo){.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_SUBMIT_INFO, .commandBuffer = s->main};
    }
'''

SUBMIT_OLD = '        VkResult sr = vkQueueSubmit2(g_vk.queue, 1, &si, VK_NULL_HANDLE);\n'
SUBMIT_NEW = '        VkResult sr = mk8r_queued ? VK_SUCCESS : vkQueueSubmit2(g_vk.queue, 1, &si, VK_NULL_HANDLE);\n'

IDLE_OLD = '''    vk_present_flush();
    vk_queue_lock();
    vkDeviceWaitIdle(g_vk.dev);
'''
IDLE_C = '''    { extern void mk8r_drain(void); mk8r_drain(); }  // MK8 (toolchain/parallel_record.py): threaded submissions
''' + IDLE_OLD
IDLE_CPP = '''    mk8r_drain();  // MK8 (toolchain/parallel_record.py): threaded submissions
''' + IDLE_OLD
SHUTDOWN_OLD = 'extern "C" void vk_imgui_backend_shutdown(void) {' + chr(10)
SHUTDOWN_NEW = 'extern "C" void mk8r_drain(void);  // MK8 (toolchain/parallel_record.py)' + chr(10) + SHUTDOWN_OLD

PASS_OLD = '''static void vk_end_pass_at(int line) {
    if (!in_pass) return;
'''
PASS_NEW = '''static void mk8r_end_pass_body(int line);
static void vk_end_pass_at(int line) {  // MK8 (toolchain/parallel_record.py): segments end after a pass
    if (!in_pass) return;
    mk8r_end_pass_body(line);
    if (mk8r_state > 0) mk8r_pass_ended();
}
static void mk8r_end_pass_body(int line) {
'''

SET_ALLOC_OLD = '    VkDescriptorSet ds = vk_alloc_set(layout);\n    VkWriteDescriptorSet w[MAX_BIND];\n'
SET_ALLOC_NEW = ('    const bool mk8r_defer_this = mk8r_defer_sets();  // MK8 (toolchain/parallel_record.py): made by a worker\n'
                 '    VkDescriptorSet ds = mk8r_defer_this ? VK_NULL_HANDLE : vk_alloc_set(layout);\n'
                 '    VkWriteDescriptorSet w[MAX_BIND];\n')
SET_UPDATE_OLD = '''    if (n) MK8_DP_CALL(MK8_DP_UPDATE, vkUpdateDescriptorSets(g_vk.dev, (uint32_t)n, w, 0, NULL));
    return ds;
}
'''
SET_UPDATE_NEW = '''    if (mk8r_defer_this) return mk8r_set_defer(layout, w, n);  // MK8 (toolchain/parallel_record.py)
''' + SET_UPDATE_OLD

PRESENT_OLD = 'void backend_present(NvnTexture *t) {\n'
PRESENT_NEW = '''static void mk8r_backend_present_body(NvnTexture *t);
void backend_present(NvnTexture *t) {  // MK8 (toolchain/parallel_record.py): present records directly
    extern void mk8r_direct(bool on);
    mk8r_direct(true);
    mk8r_backend_present_body(t);
    mk8r_direct(false);
}
static void mk8r_backend_present_body(NvnTexture *t) {
'''


def replace(text, old, new, name):
    if text.count(old) != 1:
        raise ValueError(f'Parallel record boundary changed: {name}')
    return text.replace(old, new)


def patch_vk_h(text):
    return replace(text, VKH_ANCHOR, VKH_ANCHOR + header(), 'vk.h late functions')


def patch_exec(text):
    if 'mk8_parallel_record.inc' in text:
        raise ValueError('Parallel record already prepared')
    text = replace(text, INCLUDE_ANCHOR, '#include "mk8_parallel_record.inc"  // MK8 (toolchain/parallel_record.py)\n'
                   + INCLUDE_ANCHOR, 'submission slots')
    text = replace(text, RESET_OLD, RESET_NEW, 'slot reuse')
    text = replace(text, BEGIN_OLD, BEGIN_NEW, 'main command buffer')
    text = replace(text, RETURN_OLD, RETURN_NEW, 'vk_cmd')
    text = replace(text, CBS_OLD, CBS_NEW, 'submit list')
    text = replace(text, END_OLD, END_NEW, 'submit main')
    text = replace(text, SUBMIT_OLD, SUBMIT_NEW, 'queue submit')
    text = replace(text, PASS_OLD, PASS_NEW, 'pass end')
    text = replace(text, SET_ALLOC_OLD, SET_ALLOC_NEW, 'stage_set allocation')
    text = replace(text, SET_UPDATE_OLD, SET_UPDATE_NEW, 'stage_set update')
    return text


def generated_inc():
    core = (ROOT / 'runtime/mk8/graphics/parallel_record.inc').read_text(encoding='utf-8')
    return replace(core, '// @GENERATED@\n', body(), 'generated part')


def prepare(runtime):
    vk = runtime/'nvn/vulkan'
    for name, patch in (('vk.h', patch_vk_h), ('exec.c', patch_exec)):
        path = vk/name
        path.write_text(patch(path.read_text(encoding='utf-8')), encoding='utf-8')
    (vk/'mk8_parallel_record.inc').write_text(generated_inc(), encoding='utf-8', newline='\n')
    path = vk/'device.c'
    text = replace(path.read_text(encoding='utf-8'), PRESENT_OLD, PRESENT_NEW, 'present')
    path.write_text(replace(text, IDLE_OLD, IDLE_C, 'device idle'), encoding='utf-8')
    path = vk/'imgui_glue.cpp'
    text = replace(path.read_text(encoding='utf-8'), IDLE_OLD, IDLE_CPP, 'ImGui idle')
    path.write_text(replace(text, SHUTDOWN_OLD, SHUTDOWN_NEW, 'ImGui shutdown'), encoding='utf-8')
