"""Configure MK8 4.0.1 split-screen render cadence and full-rate bloom depth."""
from guest_source import verified_bytes

UNIT = 'main_078.c'
SHA256 = 'bf737d1f150f5a61d442c88b2b2b24abd11e3d5e5d8225648c59503db99f703e'
ENTRY = 'void f_70003cd5c8(Cpu *c) {\n'
BOUNDARY = ('    if (COND_NE(c)) { goto L_70003cd688; }\n'
            '    { uint64_t ea = c->x[8] + 0x4230ull; uint64_t v = LD64(ea); c->x[9] = (uint64_t)(v); }\n')
HOOK = '    if (COND_NE(c) || mk8_split_race_full_speed()) { goto L_70003cd688; }\n'
HALF_INTERVAL = ('    c->x[9] = (uint32_t)(0u | 0x2ull);\n'
                 '    { uint64_t ea = c->x[8] + c->x[10]; ST8(ea, (uint32_t)c->x[9]); }\n')
FULL_INTERVAL = ('    c->x[9] = (uint32_t)(0u | 0x1ull);\n'
                 '    { uint64_t ea = c->x[8] + c->x[11]; ST8(ea, (uint32_t)c->x[9]); }\n')
EXTRA_VIEWS = '''static void mk8_split_set_wide_phases(uint64_t renderer, _Bool alternating) {
    const uint32_t count = LD32(renderer + 0x4228);
    if (count <= 4 || count > 8) return;
    const uint64_t groups = LD64(renderer + 0x4230);
    // In wide split screen, render players 1–4 and 5–8 on alternating frames.
    for (uint32_t view = 0; view < count; ++view) {
        ST8(groups + view * 0x410 + 0x409, alternating ? view / 4 : 0xff);
    }
}
'''
SCHEDULER_UNIT = 'main_237.c'
SCHEDULER_SHA256 = '884ce0e95ae1c0aab8c0bec615372c54b31743d37ca919a3ec438855962766eb'
SCHEDULER_ENTRY = 'void f_7000afecc8(Cpu *c) {\n'
SCHEDULER_LOOP = 'L_7000afece0:;'
SCHEDULER_INTERVAL = '    (void)(subs32(c, (uint32_t)c->x[10], 0x2ull));'
SCHEDULER_PHASE = '    (void)(adds32(c, (uint32_t)c->x[11], 0x1ull));'

BLOOM_UNIT = 'main_154.c'
BLOOM_SHA256 = 'c8617aec96557549cebc7abb879ce5a10eaa2c7fe2075dcb4e432ba0ee5f1449'
BLOOM_ENTRY = 'void f_70006b5a20(Cpu *c) {\n'
BLOOM_BOUNDARY = ('    if (((c->x[10] >> 11) & 1) != 0) { goto L_70006b5a70; }\n'
                  '    if (((c->x[10] >> 0) & 1) != 0) { goto L_70006b5a78; }\n')
# Only bloom's normalized-depth sampler visits this selector. Bits 11 and 0 mark
# the current view's available half/full maps. Preserve authored half-light scenes.
BLOOM_HOOK = ('    if (COND_HI(c) && (c->x[10] & 0x801) == 0x801 && mk8_split_race_full_speed()) {\n'
              '        uint64_t config = LD64(bloom_owner + 8);\n'
              '        if (config && !LD8(config + 0x16f0)) { goto L_70006b5a78; }\n'
              '    }\n')


def patch_scheduler(text):
    if text.count(SCHEDULER_ENTRY) != 1 or 'mk8_frame_skip_cadence' in text:
        raise ValueError('Split-screen view scheduler entry changed')
    start = text.index(SCHEDULER_ENTRY)
    end = text.index('\n}\n', start) + 3
    fn = text[start:end]
    for marker in (SCHEDULER_LOOP, SCHEDULER_INTERVAL, SCHEDULER_PHASE):
        if fn.count(marker) != 1:
            raise ValueError('Split-screen view scheduler layout changed')
    fn = fn.replace(SCHEDULER_LOOP, '''    const uint32_t views = (uint32_t)c->x[8];
    const unsigned adaptive = mk8_frame_skip_cadence(c->x[0], views, LD8(c->x[0] + 0x19));
''' + SCHEDULER_LOOP)
    fn = fn.replace(SCHEDULER_INTERVAL, '    if (adaptive) c->x[10] = adaptive;\n' + SCHEDULER_INTERVAL)
    fn = fn.replace(SCHEDULER_PHASE, '''    const unsigned view_parity = (views - (uint32_t)c->x[8]) & 1;
    if (adaptive == 2) c->x[11] = view_parity;
    // Preserve each native half-rate group's parity while splitting it across two turns.
    if (adaptive == 4 && c->x[11] <= 1) c->x[11] += view_parity * 2;
''' + SCHEDULER_PHASE)
    declaration = 'unsigned mk8_frame_skip_cadence(uint64_t, uint32_t, unsigned);\n'
    return text[:start] + declaration + fn + text[end:]


def patch(text, unit=UNIT):
    if unit == SCHEDULER_UNIT:
        return patch_scheduler(text)
    entry, boundary, replacement, label = ENTRY, BOUNDARY, HOOK + BOUNDARY.split('\n', 1)[1], 'L_70003cd688:;'
    if unit == BLOOM_UNIT:
        entry, boundary = BLOOM_ENTRY, BLOOM_BOUNDARY
        replacement, label = BLOOM_HOOK + BLOOM_BOUNDARY, 'L_70006b5a78:;'
    if text.count(entry) != 1 or text.count(boundary) != 1 or 'mk8_split_race_full_speed' in text:
        raise ValueError('Split-screen race setup boundary changed')
    start = text.index(entry)
    end = text.find('\nvoid ', start + len(entry))
    if end < 0:
        end = len(text)
    function = text[start:end]
    if boundary not in function or function.count(label) != 1:
        raise ValueError('Split-screen native full-rate branch changed')
    function = function.replace(boundary, replacement)
    if unit == BLOOM_UNIT:
        function = function.replace(entry, entry + '    const uint64_t bloom_owner = c->x[0];\n')
    declarations = '_Bool mk8_split_race_full_speed(void);\n'
    if unit == UNIT:
        for marker, alternating in ((HALF_INTERVAL, 1), (FULL_INTERVAL, 0)):
            if function.count(marker) != 1:
                raise ValueError('Split-screen view phase commit boundary changed')
            function = function.replace(marker, marker + f'    mk8_split_set_wide_phases(c->x[8], {alternating});\n')
        declarations += EXTRA_VIEWS
    return text[:start] + declarations + function + text[end:]


def patch_unit(src, output, original=None):
    original = src if original is None else original
    hashes = {UNIT: SHA256, BLOOM_UNIT: BLOOM_SHA256, SCHEDULER_UNIT: SCHEDULER_SHA256}
    if original.name not in hashes or original.parent.name != 'main':
        return src
    expected = hashes[original.name]
    if src.name != original.name:
        raise ValueError('Split-screen cadence received an unexpected generated unit')
    verified_bytes(original, expected, 'Split-screen cadence requires the verified MK8 4.0.1 generated unit')
    target = output / 'split_race_cadence' / src.name
    # main_078 also owns the Mii model heap guard. Patch the preceding adapter's output.
    text = patch(src.read_text(encoding='utf-8'), original.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding='utf-8', newline='\r\n')
    return target
