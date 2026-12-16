"""Exercise and measure the prepared per-thread Vulkan pipeline-key cache."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain'))
from host import prepare_host_sources
from native import DEFAULT_COMPILER, TARGET_FLAGS, WINDOWS, cc, compiler_env


class PipelineKeyCacheTests(unittest.TestCase):
    def prepare(self, output):
        runtime = prepare_host_sources(ROOT/'upstream/smm2recomp/recomp', output)
        return (runtime/'nvn/vulkan/exec.c').read_text(encoding='utf-8')

    def test_pipeline_inputs_invalidate_and_unrelated_bindings_reuse(self):
        with tempfile.TemporaryDirectory() as folder:
            text = self.prepare(Path(folder))
            start = text.index('static bool apply_state(')
            apply = text[start:text.index('static void exec_list(', start)]
            cases = dict(re.findall(r'        case (CMD_\w+):(.*?)(?=\n        case |\n    default:)', apply, re.S))
            relevant = {
                'CMD_BIND_BLEND', 'CMD_BIND_CHANNEL_MASK', 'CMD_BIND_COLOR', 'CMD_BIND_MULTISAMPLE',
                'CMD_BIND_POLYGON', 'CMD_BIND_VERTEX_ATTRIB', 'CMD_BIND_VERTEX_STREAM',
                'CMD_SET_RENDER_TARGETS', 'CMD_SET_DEPTH_CLAMP', 'CMD_SET_POINT_SIZE',
            }
            self.assertTrue(relevant <= cases.keys())
            for command in relevant:
                with self.subTest(command=command):
                    self.assertIn('s->pipe_revision++;', cases[command])
            for command in ('CMD_BIND_PROGRAM', 'CMD_BIND_VERTEX_BUFFERS', 'CMD_BIND_UNIFORM_BUFFERS',
                            'CMD_BIND_STORAGE_BUFFERS', 'CMD_BIND_TEXTURES', 'CMD_BIND_IMAGES',
                            'CMD_SET_VIEWPORTS', 'CMD_SET_SCISSORS', 'CMD_SET_DEPTH_RANGES'):
                with self.subTest(unrelated=command):
                    self.assertNotIn('s->pipe_revision++;', cases[command])
            self.assertIn('uint64_t pipe_revision = st.pipe_revision + 1;', text)
            self.assertEqual(text.count('pipe_key_cached('), 3)

    @unittest.skipUnless(DEFAULT_COMPILER.is_file(), 'Native compiler required')
    def test_repeated_keys_build_once_and_thread_caches_are_independent(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            text = self.prepare(out/'host')
            hash_start = text.index('static uint64_t hash_words(')
            hash_function = text[hash_start:text.index('static uint64_t hmix(', hash_start)]
            cache_start = text.index('// pipe_revision covers every ExecState input')
            cache = text[cache_start:text.index('static void draw(CmdRec *r, bool indexed) {', cache_start)]
            memeq_start = text.index('static inline bool mk8_memeq(')  # (toolchain/translator_memo.py: the cache compares with it)
            cache = text[memeq_start:text.index('\n}\n', memeq_start) + 3] + cache
            source = out/'pipeline_key_cache.c'
            source.write_text(r'''
#include <assert.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <pthread.h>
#include <time.h>
typedef struct { uint64_t pipe_revision, value; } ExecState;
typedef struct { uint32_t color[8], depth, stencil, ncolor, samples; } PassLayout;
typedef struct { uint64_t id; } Prog;
typedef struct { uint64_t words[88]; } PipeKey;
static _Atomic unsigned builds;
static void pipe_key(const ExecState *s, const PassLayout *pl, Prog *pr, int topo_class, PipeKey *out) {
    builds++;
    memset(out, 0, sizeof *out);
    out->words[0] = s->value;
    out->words[1] = pr->id;
    out->words[2] = pl->color[0];
    out->words[3] = (uint32_t)topo_class;
}
''' + hash_function + cache + r'''
static ExecState state = {.pipe_revision=1, .value=17};
static PassLayout layout = {.color={VK_FORMAT_R8G8B8A8_UNORM}, .samples=1};
static Prog program = {.id=23};
enum { N = 100000 };
static volatile uint64_t sink;

static void *thread_check(void *arg) {
    (void)arg;
    PipeKey first, current;
    uint64_t hash = pipe_key_cached(&state, &layout, &program, 2, &first);
    for (int i = 0; i < 1000; i++) {
        assert(pipe_key_cached(&state, &layout, &program, 2, &current) == hash);
        assert(!memcmp(&first, &current, sizeof first));
    }
    return NULL;
}

int main(void) {
    PipeKey direct, cached;
    clock_t started = clock();
    for (int i = 0; i < N; i++) {
        pipe_key(&state, &layout, &program, 2, &direct);
        sink ^= hash_words(0xcbf29ce484222325ull, &direct, sizeof direct);
    }
    double direct_ms = (double)(clock() - started) * 1000.0 / CLOCKS_PER_SEC;
    builds = 0;
    started = clock();
    uint64_t hash = pipe_key_cached(&state, &layout, &program, 2, &cached);
    assert(!memcmp(&direct, &cached, sizeof direct));
    for (int i = 0; i < N; i++) {
        PipeKey current;
        assert(pipe_key_cached(&state, &layout, &program, 2, &current) == hash);
        assert(!memcmp(&cached, &current, sizeof cached));
        sink ^= current.words[0];
    }
    double cached_ms = (double)(clock() - started) * 1000.0 / CLOCKS_PER_SEC;
    assert(builds == 1);
    printf("100000 repeated pipeline keys: direct %.3f ms; cached %.3f ms, 1 build\n", direct_ms, cached_ms);

    state.pipe_revision++;
    state.value = 29;
    assert(pipe_key_cached(&state, &layout, &program, 2, &cached) != hash);
    assert(builds == 2);
    layout.color[0]++;
    pipe_key_cached(&state, &layout, &program, 2, &cached);
    assert(builds == 3);
    Prog other_program = {.id=31};
    pipe_key_cached(&state, &layout, &other_program, 2, &cached);
    assert(builds == 4);
    pipe_key_cached(&state, &layout, &other_program, 1, &cached);
    assert(builds == 5);
    ExecState other_state = state;
    pipe_key_cached(&other_state, &layout, &other_program, 1, &cached);
    assert(builds == 6);
    pipe_key_cached(&other_state, &layout, &other_program, 1, &cached);
    assert(builds == 6);

    pthread_t first, second;
    assert(!pthread_create(&first, NULL, thread_check, NULL));
    assert(!pthread_create(&second, NULL, thread_check, NULL));
    assert(!pthread_join(first, NULL));
    assert(!pthread_join(second, NULL));
    assert(builds == 8);
    return 0;
}
'''.replace('VK_FORMAT_R8G8B8A8_UNORM', '44'), encoding='utf-8')
            exe = out/('pipeline_key_cache.exe' if WINDOWS else 'pipeline_key_cache')
            built = subprocess.run([*cc(), *TARGET_FLAGS, '-std=c11', '-O2', '-UNDEBUG', '-pthread',
                                    str(source), '-o', str(exe)], env=compiler_env(), capture_output=True,
                                   text=True, timeout=120)
            self.assertEqual(built.returncode, 0, built.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
            self.assertEqual(run.returncode, 0, run.stdout+run.stderr)
            print(run.stdout.strip())


if __name__ == '__main__':
    unittest.main()
