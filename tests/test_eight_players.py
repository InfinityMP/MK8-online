"""5-8 player split screen (issue #261): host seats, the mk8dx-8p port's site list and the unit splice.

The generated game code is private: the splice is checked on small synthetic units here, and on the real 4.0.1 units
by a build (toolchain/eight_players.py stops at any site another adapter changed)."""
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain'))
from host import prepare_host_sources
import eight_players
import eight_players_gen


class EightPlayerTests(unittest.TestCase):
    def test_prepared_input_has_eight_seats(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = prepare_host_sources(ROOT/'upstream/smm2recomp/recomp', Path(folder))
            source = (runtime/'hle/input.c').read_text(encoding='utf-8')
            self.assertEqual(re.findall(r'#define EXTRA_PADS (\d+)', source), ['7'])
            # Arrays indexed by player or Npad id: never a fixed four.
            for declaration in ('SDL_JoystickID slots[1 + EXTRA_PADS][2];', 'static _Atomic uint64_t held[1 + EXTRA_PADS];',
                                'static _Atomic unsigned mk8_title_held_axes[1 + EXTRA_PADS];',
                                'SDL_JoystickID slots[1 + EXTRA_PADS][2], first, second;'):
                self.assertIn(declaration, source)
            self.assertNotIn('SDL_JoystickID slots[4][2]', source)
            self.assertIn('min > 1 + EXTRA_PADS', source)
            self.assertIn('row > 1 + EXTRA_PADS', source)
            # The settings page can request all eight editor names; both copies stay within their destinations.
            self.assertIn('memcpy(out, mk8_slot_names, 4 * sizeof mk8_slot_names[0]);', source)
            self.assertIn('if (capacity > 1 + EXTRA_PADS) capacity = 1 + EXTRA_PADS;', source)
            self.assertIn('memcpy(names, mk8_mail.names, capacity * sizeof mk8_mail.names[0]);', source)
            self.assertIn('_Static_assert(1 + EXTRA_PADS <= MK8_MOTION_SLOTS', source)

    def test_boot_runs_before_main_constructors(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = prepare_host_sources(ROOT/'upstream/smm2recomp/recomp', Path(folder))
            main = (runtime/'main.c').read_text(encoding='utf-8')
            body = main[main.index('static void rtld_init_main(Cpu *c) {'):]
            self.assertLess(body.index('mk8_8p_boot(c);'), body.index('module_init('))

    def test_boundary_is_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = Path(folder)
            (runtime/'hle').mkdir()
            (runtime/'hle/input.c').write_text('#define EXTRA_PADS 5\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                eight_players.prepare(runtime)



class EightPlayerSiteTests(unittest.TestCase):
    def test_site_list_matches_the_vendored_source(self):
        sys.path.insert(0, str(ROOT/'tools'))
        import eight_players_sites
        data = json.loads((ROOT/'runtime/mk8/eight_players/sites.json').read_text(encoding='utf-8'))
        self.assertEqual(data['source_sha256'], eight_players_sites.source_digest(),
                         'run tools/eight_players_sites.py after changing runtime/mk8/eight_players')
        inc = (ROOT/'runtime/mk8/eight_players/eight_players_sites.inc').read_text(encoding='utf-8')
        self.assertIn(f'#define MK8_8P_SITE_COUNT {len(data["sites"])}', inc)
        self.assertEqual(inc.count('MK8_8P_SITE(0x'), len(data['sites']))
        # Every site and word has a generator patch, at the main base.
        self.assertEqual(set(eight_players_gen.PATCHES),
                         {int(s['addr'], 16) for s in data['sites']} | {int(w['addr'], 16) for w in data['words']})

    def test_site_list_is_part_of_the_game_library_key(self):
        # (a launcher runtime-only update keeps the game library only while its key is unchanged)
        import build
        self.assertIn(eight_players.SITES, build.guest_input_files())
        self.assertIn(ROOT/'toolchain/eight_players_gen.py', build.guest_input_files())

    def test_generator_boundary(self):
        # eight_players_gen renders with emit_function's own jump/refs (the pinned gen.py).
        gen = (ROOT/'upstream/smm2recomp/recomp/tools/gen.py').read_text(encoding='utf-8')
        emit = gen[gen.index('    def emit_function(self, entry, end, labels, tables, hle):'):gen.index('\nimport patches')]
        for needle in ('        def jump(t):', '        refs = set()', "                out.append('    ' + PATCHES[a](self, a))",
                       '    def render_single(self, ins, a, jump, refs):'):
            self.assertIn(needle, emit if not needle.startswith('    def render') else gen)


UNIT = """#include "cpu.h"
void f_7000000100(Cpu *c);
void f_7000000000(Cpu *c) {
    FN_ENTER(0x7000000000ull);
    c->x[8] = (uint64_t)(4ull);
L_7000000004:;
    (void)(subs32(c, (uint32_t)c->x[8], 0x3ull));
    if (COND_HI(c)) { goto L_7000000004; }
    c->x[30] = 0x7000000010ull; f_7000000100(c);
    return;
}
void f_7000000020(Cpu *c) {
    FN_ENTER(0x7000000020ull);
    return;
}
"""


class EightPlayerSpliceTests(unittest.TestCase):
    def variant(self, unit):
        return eight_players.functions(unit.replace(
            '    (void)(subs32(c, (uint32_t)c->x[8], 0x3ull));\n',
            '    switch (LD32(0x7000000008ull)) { case 0x71001d1fu: { (void)(subs32(c, (uint32_t)c->x[8], 0x7ull)); } break; '
            'default: { (void)(subs32(c, (uint32_t)c->x[8], 0x3ull)); } break; }\n').replace(
            '    if (COND_HI(c)) { goto L_7000000004; }\n',
            '    if (COND_HI(c)) { goto L_7000000004; }\n    { extern void mk8_8p_inline(Cpu *, uint64_t); mk8_8p_inline(c, 0x7000000010ull); }\n'
            '    if (0) { __attribute__((musttail)) return f_7000000200(c); }\n'))[0]

    def test_sites_apply_over_another_adapters_change(self):
        current = UNIT.replace('    FN_ENTER(0x7000000000ull);\n', '    FN_ENTER(0x7000000000ull);\n    other_adapter(c);\n')
        text, changed = eight_players.splice(current, UNIT, self.variant(UNIT))
        self.assertEqual(changed, ['f_7000000000'])
        self.assertIn('other_adapter(c);', text)
        self.assertIn('case 0x71001d1fu', text)
        self.assertIn('mk8_8p_inline(c, 0x7000000010ull)', text)
        self.assertLess(text.index('void f_7000000200(Cpu *c);'), text.index('void f_7000000000(Cpu *c) {'))

    def test_a_site_changed_by_another_adapter_stops(self):
        current = UNIT.replace('0x3ull));', '0x3ull)); other_adapter(c);')
        with self.assertRaises(ValueError):
            eight_players.splice(current, UNIT, self.variant(UNIT))

    def test_unit_without_sites_is_unchanged(self):
        text, changed = eight_players.splice(UNIT, UNIT, eight_players.functions(UNIT)[0])
        self.assertEqual((text, changed), (UNIT, []))


if __name__ == '__main__':
    unittest.main()
