"""Compiled, isolated recording proof; never prepares into a game build."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'toolchain'))
from host import LINUX_SDK, prepare_host_sources
from native import DEFAULT_COMPILER, TARGET_FLAGS, WINDOWS, cc, compiler_env


def serial_reference(text):
    """Use the prepared draw's actual call expressions, without resolution/state caching."""
    start = text.index('static void draw_(CmdRec *r, bool indexed) {')
    draw = text[start:text.index('\nstatic void debug_draw', start)]
    emitter = (ROOT / 'runtime/mk8/graphics/draw_packets.inc').read_text(encoding='utf-8')
    missing = set(re.findall(r'\b(vkCmd\w+)\s*\(', draw)) - set(re.findall(r'\b(vkCmd\w+)\s*\(', emitter))
    if missing:
        raise AssertionError('Prepared draw now requires additional commands: ' + ', '.join(sorted(missing)))

    def call(source, name):
        match = re.search(r'\b' + name + r'\(', source)
        if not match:
            raise AssertionError('Prepared command changed: ' + name)
        depth = 1
        for end in range(match.end(), len(source)):
            depth += (source[end] == '(') - (source[end] == ')')
            if not depth:
                return source[match.start():end + 1] + ';'
        raise AssertionError('Unbalanced prepared command: ' + name)

    def command(name, replacements=()):
        result = call(draw, name)
        for old, new in replacements:
            if old not in result:
                raise AssertionError('Prepared command operand changed: ' + old)
            result = result.replace(old, new)
        return result

    stage = text[text.index('static VkDescriptorSet stage_set('):]
    write = re.search(r'w\[n\] = \(VkWriteDescriptorSet\)\{[^;]+;', stage).group()
    update = 'if (n) ' + call(stage, 'vkUpdateDescriptorSets').replace('g_vk.dev', 'device')
    result = '''
static VkDescriptorSet serial_stage(VkDevice device, VkDescriptorPool pool, const Raw *r, uint32_t stage) {
    VkDescriptorSet ds;
    VkDescriptorSetAllocateInfo a = {.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
        .descriptorPool = pool, .descriptorSetCount = 1, .pSetLayouts = &r->draw.sets[stage]};
    CHECK(vkAllocateDescriptorSets(device, &a, &ds));
    VkWriteDescriptorSet w[96];
    VkDescriptorBufferInfo bi[96];
    VkDescriptorImageInfo ii[96];
    uint32_t n = 0;
    for (uint32_t i = 0; i < r->nd; i++) {
        const Mk8DpDescriptor *b = &r->desc[i];
        if (b->set != stage) continue;
''' + write + '''
        if (b->type == VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER) {
            ii[n] = b->value.image; w[n].pImageInfo = &ii[n];
        } else { bi[n] = b->value.buffer; w[n].pBufferInfo = &bi[n]; }
        n++;
    }
''' + update + '''
    return ds;
}
static void serial_draw(VkDevice device, VkCommandBuffer cb, VkDescriptorPool pool, const Raw *r) {
    const Mk8DpDraw *d = &r->draw;
    const Mk8DpDynamic *dynamic = &d->dynamic;
    VkBool32 dt = dynamic->depth_test, dw = dynamic->depth_write, sten = dynamic->stencil_test;
    VkCompareOp dop = dynamic->depth_compare;
'''
    for name, substitutions in (
        ('vkCmdBindPipeline', [('pp->pipe', 'd->pipeline')]),
        ('vkCmdSetDepthTestEnable', []), ('vkCmdSetDepthWriteEnable', []),
        ('vkCmdSetDepthCompareOp', []), ('vkCmdSetStencilTestEnable', []),
    ):
        result += command(name, substitutions) + '\n'
    result += '''
    for (int f = 0; f < 2; f++) {
        const VkStencilOpState *s = &dynamic->stencil[f];
        uint32_t v[7] = {s->failOp, s->passOp, s->depthFailOp, s->compareOp,
                         s->compareMask, s->writeMask, s->reference};
        VkStencilFaceFlags face = f ? VK_STENCIL_FACE_BACK_BIT : VK_STENCIL_FACE_FRONT_BIT;
'''
    for name in ('vkCmdSetStencilOp', 'vkCmdSetStencilCompareMask', 'vkCmdSetStencilWriteMask', 'vkCmdSetStencilReference'):
        result += command(name) + '\n'
    result += '''
    }
    VkCullModeFlags cm = dynamic->cull;
    VkFrontFace ff = dynamic->front;
    VkPrimitiveTopology tp = dynamic->topology;
    VkBool32 pre = dynamic->restart, on = dynamic->bias_enable;
    float f[3] = {dynamic->bias[2], dynamic->bias[0], dynamic->bias[1]};
'''
    result += command('vkCmdSetBlendConstants', [('st.blend_color', 'dynamic->blend')]) + '\n'
    for name in ('vkCmdSetCullMode', 'vkCmdSetFrontFace', 'vkCmdSetPrimitiveTopology', 'vkCmdSetPrimitiveRestartEnable',
                 'vkCmdSetDepthBiasEnable', 'vkCmdSetDepthBias'):
        result += command(name) + '\n'
    result += '''
    VkDescriptorSet sets[3];
    sets[0] = serial_stage(device, pool, r, 0);
    vkCmdSetViewport(cb, 0, 1, &dynamic->viewport);
    vkCmdSetScissor(cb, 0, 1, &dynamic->scissor);
    for (uint32_t s = 1; s < d->set_count; s++) sets[s] = serial_stage(device, pool, r, s);
'''
    result += command('vkCmdBindDescriptorSets', [('pr->layout', 'd->layout'), ('pr->gi ? 3 : 2', 'd->set_count')]) + '\n'
    result += 'if (d->indexed) ' + command('vkCmdBindIndexBuffer', [
        ('ib.buf', 'd->index_buffer'), ('ib.off', 'd->index_offset'), ('itype_vk', 'd->index_type')]) + '\n'
    result += '''
    for (uint32_t i = 0; i < r->nv; i++) {
        uint32_t s = r->vertices[i].binding;
        VkBuffer dbuf = r->vertices[i].buffer;
        VkDeviceSize doff = r->vertices[i].offset;
'''
    result += command('vkCmdBindVertexBuffers') + '\n}\n'
    result += '''
    uint32_t count = d->count, icount = d->count, first = d->first, base_inst = d->first_instance;
    uint32_t run_n[1] = {d->instances}, run_at[1] = {0}, ri = 0;
    int32_t base_vertex = d->vertex_offset;
'''
    result += 'if (!d->indexed) ' + command('vkCmdDraw') + '\nelse ' + command('vkCmdDrawIndexed') + '\n}\n'
    return result


@unittest.skipIf(WINDOWS, 'This proof harness currently needs POSIX threads and the Linux Vulkan SDK')
@unittest.skipUnless(DEFAULT_COMPILER.is_file(), 'Native compiler required')
class DrawPacketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='mk8-draw-packets-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.out = Path(cls.temp.name)
        cls.runtime = prepare_host_sources(ROOT / 'upstream/smm2recomp/recomp', cls.out / 'prepared')
        queue = (cls.runtime / 'nvn/buildsync.c').read_text(encoding='utf-8')
        if 'if (claimed) unlink_job(q, j);' not in queue or 'if (claimed) run_job(j);' not in queue:
            raise AssertionError('The prepared shader_storage queue fixes are required')
        text = (cls.runtime / 'nvn/vulkan/exec.c').read_text(encoding='utf-8')
        (cls.out / 'serial_draw.inc').write_text(serial_reference(text), encoding='utf-8')
        cls.flags = [*cc(), *TARGET_FLAGS, '-std=gnu11', '-O2', '-g', '-UNDEBUG', '-pthread',
                     '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-Wno-unused-function',
                     '-I' + str(cls.runtime), '-I' + str(cls.runtime / 'nvn'), '-I' + str(cls.out),
                     '-I' + str(LINUX_SDK / 'include'), '-I' + str(ROOT / 'runtime/mk8/graphics')]

    def compile(self, name, extra=(), libs=(), optional=False):
        exe = self.out / name
        result = subprocess.run([*self.flags, *extra, ROOT / 'tests/draw_packets.c', '-o', exe, *libs],
                                env=compiler_env(), capture_output=True, text=True, timeout=120)
        unavailable = ('cannot find -l', 'library not found for -l', 'unsupported option', 'unsupported argument',
                       "fatal error: 'shaderc/shaderc.h' file not found")
        if optional and result.returncode and any(reason in result.stderr for reason in unavailable):
            self.skipTest('Optional native capability unavailable: ' + result.stderr[-1800:])
        self.assertEqual(result.returncode, 0, result.stderr)
        return exe

    def run_fixture(self, exe, *args, env=None):
        result = subprocess.run([exe, *map(str, args)], env={**compiler_env(), **(env or {})},
                                capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        if result.stdout:
            print(result.stdout.strip())

    def test_prepared_queue_and_serial_command_equivalence(self):
        exe = self.compile('spies')
        for workers in (1, 2, 4):
            with self.subTest(workers=workers):
                self.run_fixture(exe, workers, 100)

    def test_address_and_undefined_sanitizers(self):
        exe = self.compile('asan', ['-O1', '-fsanitize=address,undefined', '-fno-omit-frame-pointer'], optional=True)
        self.run_fixture(exe, 4, 100, env={'ASAN_OPTIONS': 'detect_leaks=1', 'UBSAN_OPTIONS': 'halt_on_error=1'})

    @unittest.skipUnless(os.environ.get('MK8_DRAW_PACKET_TSAN') == '1', 'Opt in with MK8_DRAW_PACKET_TSAN=1')
    def test_thread_sanitizer(self):
        exe = self.compile('tsan', ['-O1', '-fsanitize=thread'], optional=True)
        result = subprocess.run([exe, '4', '100'], env=compiler_env(), capture_output=True, text=True, timeout=120)
        if 'unexpected memory mapping' in result.stderr or 'ADDR_NO_RANDOMIZE' in result.stderr:
            self.skipTest('ThreadSanitizer cannot reserve its shadow memory in this environment')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(os.environ.get('MK8_DRAW_PACKET_VULKAN') == '1', 'Opt in with MK8_DRAW_PACKET_VULKAN=1')
    def test_offscreen_vulkan_and_recording_benchmark(self):
        deps = subprocess.run(['pkg-config', '--libs', '--static', 'shaderc_combined', 'glslang', 'SPIRV-Tools'],
                              capture_output=True, text=True, timeout=15)
        if deps.returncode:
            self.skipTest('Local shaderc/glslang development libraries unavailable: ' + deps.stderr)
        libs = ['-lvulkan', '-Wl,--start-group', *shlex.split(deps.stdout), '-lSPIRV', '-Wl,--end-group', '-lstdc++', '-lm']
        exe = self.compile('offscreen', ['-DMK8_DP_REAL_VULKAN=1'], libs, optional=True)
        env = compiler_env()
        icd = Path('/usr/share/vulkan/icd.d/lvp_icd.x86_64.json')
        if icd.is_file():
            env['VK_ICD_FILENAMES'] = str(icd)
        result = subprocess.run([exe], env=env, capture_output=True, text=True, timeout=180)
        if result.returncode == 77:
            self.skipTest(result.stdout + result.stderr)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(result.stdout.strip())


if __name__ == '__main__':
    unittest.main()
