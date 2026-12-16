"""Scripted players 2-4 (toolchain/script_players.py): patch boundaries and the parser's behavior."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'toolchain'))
import script_players  # noqa: E402

# The upstream fragments the patch replaces, in the order they appear in runtime/hle/input.c.
UPSTREAM = ('#define EXTRA_PADS 3\n' + script_players.DECLARED +
            'static bool extra_connected(int i) {\n    return seats(i) || (i == 0 && script2_on());\n}\n'
            'void held(int i) { x = (i==0 ? script2_buttons : 0) + (i==0 ? script2_lx : 0) + (i==0 ? script2_ly : 0); }\n'
            'void input_frame(uint64_t frame) {\n' + script_players.POLLED + '}\n'
            'void fill(int i) { y = (i == 0 ? script2_buttons : 0) + (i == 0 ? script2_lx : 0) + (i == 0 ? script2_ly : 0); }\n'
            'void trace(void) { p2 |= script2_buttons; }\n')

HARNESS = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define EXTRA_PADS 3
%s
static const char *const names[16] = {"A", "B", "X", "Y", "LSTICK", "RSTICK", "L", "R", "ZL", "ZR", "PLUS", "MINUS",
                                      "LEFT", "UP", "RIGHT", "DOWN"};
int main(int argc, char **argv) {
    uint64_t frame = strtoull(argv[1], NULL, 10);
    script_extra_poll(frame, names);
    for (int i = 0; i < EXTRA_PADS; i++)
        printf("%%d %%d %%llu %%d %%d\n", i + 2, script_extra_on(i), (unsigned long long)script_extra_buttons[i],
               script_extra_lx[i], script_extra_ly[i]);
    printf("p2 %%llu %%d\n", (unsigned long long)script2_buttons, script2_on());
    return 0;
}
'''


class PatchTests(unittest.TestCase):
    def test_every_scripted_player_reaches_each_reader(self):
        text = script_players.patch(UPSTREAM)
        self.assertIn('script_extra_on(i)', text)
        self.assertEqual(text.count('script_extra_buttons[i]'), 2)
        self.assertIn('script_extra_poll(frame, names);', text)
        self.assertNotIn('getenv("LARECOMP_INPUT2")', text.split('script_extra_poll(uint64_t')[1])
        self.assertIn('p2 |= script2_buttons', text)  # (the macro keeps player 2's readers)

    def test_patch_is_idempotent(self):
        once = script_players.patch(UPSTREAM)
        self.assertEqual(script_players.patch(once), once)

    def test_changed_upstream_is_refused(self):
        with self.assertRaises(ValueError):
            script_players.patch(UPSTREAM.replace('(i == 0 && script2_on())', '(i == 0 && other())'))


@unittest.skipUnless(shutil.which('cc'), 'needs a C compiler')
class ParserTests(unittest.TestCase):
    def run_frame(self, frame, env):
        with tempfile.TemporaryDirectory() as folder:
            source, exe = Path(folder) / 'h.c', Path(folder) / 'h'
            source.write_text(HARNESS % script_players.SCRIPTED, encoding='utf-8')
            subprocess.run(['cc', '-std=c11', '-D_POSIX_C_SOURCE=200809L', '-Wall', '-Werror', '-o', exe, source],
                           check=True)
            clean = {k: v for k, v in os.environ.items() if not k.startswith('LARECOMP_INPUT')}
            out = subprocess.run([exe, str(frame)], env={**clean, **env}, capture_output=True, text=True, check=True)
        return out.stdout.splitlines()

    def test_players_three_and_four_follow_their_own_scripts(self):
        env = {'LARECOMP_INPUT3': '100:A:50,120:STICK_LEFT:10', 'LARECOMP_INPUT4': '0:B:1000,200:A:5'}
        lines = self.run_frame(125, env)
        self.assertEqual(lines[0], '2 0 0 0 0')            # player 2: no script, not connected
        self.assertEqual(lines[1], '3 1 1 -32767 0')       # player 3: A held, stick left
        self.assertEqual(lines[2], '4 1 2 0 0')            # player 4: B held, A not yet
        self.assertEqual(lines[3], 'p2 0 0')

    def test_player_two_keeps_its_variable_and_names(self):
        lines = self.run_frame(5, {'LARECOMP_INPUT2': '0:ZR:10,0:STICK_UP:10'})
        self.assertEqual(lines[0], '2 1 512 0 32767')
        self.assertEqual(lines[3], 'p2 512 1')
        self.assertEqual(self.run_frame(10, {'LARECOMP_INPUT2': '0:ZR:10'})[0], '2 1 0 0 0')  # (released after 10)


if __name__ == '__main__':
    unittest.main()
