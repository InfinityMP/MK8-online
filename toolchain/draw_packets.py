"""Opt-in exclusive draw timings and conservative pass-candidate counts."""
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parents[1]
TOKENS = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*[\s\S]*?\*/')


def masked(text):
    return TOKENS.sub(lambda match: ' ' * len(match[0]), text)


def function_span(text, name):
    pattern = rf'^[ \t]*(?:static\s+)?(?:inline\s+)?\w+[ \t*]+{re.escape(name)}\s*\([^;{{}}]*\)\s*\{{'
    matches = list(re.finditer(pattern, masked(text), re.MULTILINE))
    if len(matches) != 1:
        raise ValueError(f'Draw profiling function boundary changed: {name}')
    start, opening = matches[0].start(), matches[0].end() - 1
    clean = masked(text)
    depth = 1
    for end in range(opening + 1, len(text)):
        depth += (clean[end] == '{') - (clean[end] == '}')
        if not depth:
            return start, opening + 1, end + 1
    raise ValueError(f'Unterminated draw profiling function: {name}')


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Draw profiling boundary changed: {old[:100]}')
    return text.replace(old, new)


def wrap_calls(body, pattern, category, minimum=1):
    clean = masked(body)
    matches = list(re.finditer(rf'\b(?:{pattern})\s*\(', clean))
    if len(matches) < minimum:
        raise ValueError(f'Draw profiling calls missing: {pattern}')
    insertions = []
    for match in matches:
        depth = 1
        end = match.end()
        while depth and end < len(clean):
            depth += (clean[end] == '(') - (clean[end] == ')')
            end += 1
        if depth:
            raise ValueError('Unterminated draw profiling call')
        insertions.extend(((match.start(), f'MK8_DP_CALL({category}, '), (end, ')')))
    for position, text in sorted(insertions, reverse=True):
        body = body[:position] + text + body[position:]
    return body


def patch(text):
    if '#include "mk8_draw_profile.inc"' in text:
        raise ValueError('Draw profiling already prepared')
    text = replace(text, 'static uint64_t stat_upload_bytes;\n',
                   'static uint64_t stat_upload_bytes;\n#include "mk8_draw_profile.inc"\n')
    functions = {
        'backend_execute': 'MK8_DP_EXEC', 'draw_': 'MK8_DP_RESOURCE',
        'vk_wait_seq': 'MK8_DP_WAIT', 'prog_ready': 'MK8_DP_PIPELINE',
        'vk_alloc_set': 'MK8_DP_ALLOCATE', 'vk_transient_copy': 'MK8_DP_COPY',
        'guest_copy': 'MK8_DP_COPY', 'guest_direct': 'MK8_DP_RESOURCE',
        'cbuf_info': 'MK8_DP_DESCRIPTORS', 'texture_info': 'MK8_DP_RESOURCE',
        'stage_set': 'MK8_DP_DESCRIPTORS', 'begin_pass': 'MK8_DP_RESOURCE',
        'alias_draw_check': 'MK8_DP_RESOURCE', 'resolve_feedback': 'MK8_DP_RESOURCE',
    }
    for name, category in functions.items():
        start, opening, end = function_span(text, name)
        body = text[opening:end]
        if name == 'draw_':
            body = replace(body, '    uint64_t prof_tk_ =',
                           '    mk8_dp_phase(&mk8_dp_scope, MK8_DP_PIPELINE);\n    uint64_t prof_tk_ =')
            body = replace(body, '    // ---- depth / stencil (dynamic)',
                           '    mk8_dp_phase(&mk8_dp_scope, MK8_DP_DYNAMIC);\n    // ---- depth / stencil (dynamic)')
            body = replace(body, '    // ---- indices (',
                           '    mk8_dp_phase(&mk8_dp_scope, MK8_DP_COPY);\n    // ---- indices (')
            body = replace(body, '    // ---- draw\n',
                           '    mk8_dp_phase(&mk8_dp_scope, MK8_DP_DRAW);\n    // ---- draw\n')
            body = replace(body, '    stat_draws++;\n    cum_draws++;', '''    if (mk8_dp_enabled) mk8_dp_draw(
        (mk8_oq[cur_sub].active ? MK8_DP_QUERY : 0) |
        ((pr->vi->uses_gmem_store || pr->fi->uses_gmem_store) ? MK8_DP_STORE : 0) |
        ((!native || pr->gi || nruns > 1 || run_gold[0]) ? MK8_DP_SPECIAL : 0));
    stat_draws++;
    cum_draws++;''')
            body = wrap_calls(body, r'vkCmd\w+', 'MK8_DP_RECORD', minimum=15)
            body = wrap_calls(body, 'mk8_job_ready', 'MK8_DP_WAIT')
        if name == 'prog_ready':
            body = wrap_calls(body, 'mk8_job_ready', 'MK8_DP_WAIT')
        if name == 'stage_set':
            body = wrap_calls(body, 'vkUpdateDescriptorSets', 'MK8_DP_UPDATE')
        if name == 'begin_pass':
            body = replace(body, '    vkCmdBeginRendering(cb, &ri);',
                           '    vkCmdBeginRendering(cb, &ri);\n    mk8_dp_pass_begin();\n'
                           '    if (mk8_dp_enabled && mk8_oq[cur_sub].active) mk8_dp_reject(MK8_DP_QUERY);')
        text = text[:opening] + f'\n    MK8_DP_SCOPE({category});' + body + text[end:]
    text = replace(text, 'static void vk_end_pass_at(int line) {\n    if (!in_pass) return;',
                   'static void vk_end_pass_at(int line) {\n    if (!in_pass) return;\n    mk8_dp_pass_end();')
    text = replace(text, 'void vk_exec_init(void) {', '''void vk_exec_init(void) {
    const char *mk8_dp_mode = getenv("MK8_DRAW_PROFILE");
    mk8_dp_enabled = mk8_dp_mode && strcmp(mk8_dp_mode, "0") != 0;
    memset(&mk8_dp, 0, sizeof mk8_dp);''')
    text = replace(text, 'void vk_prof_frame(uint64_t frame, uint64_t present_ns) {',
                   'void vk_prof_frame(uint64_t frame, uint64_t present_ns) {\n    mk8_dp_frame(frame);')
    text = replace(text, '        case CMD_UPDATE_UNIFORM_BUFFER:\n',
                   '        case CMD_UPDATE_UNIFORM_BUFFER:\n            mk8_dp_reject(MK8_DP_MUTATION);\n')
    return text


def prepare(runtime):
    path = runtime / 'nvn/vulkan/exec.c'
    text = patch(path.read_text(encoding='utf-8'))
    shutil.copyfile(ROOT / 'runtime/mk8/graphics/draw_profile.inc', path.with_name('mk8_draw_profile.inc'))
    path.write_text(text, encoding='utf-8')
