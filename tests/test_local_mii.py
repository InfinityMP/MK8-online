import os
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain'))
from native import DEFAULT_COMPILER


@unittest.skipUnless(DEFAULT_COMPILER.is_file(), 'Native compiler required')
class LocalMiiTests(unittest.TestCase):
    def test_saved_mii_refresh_and_index_use_real_database_entry(self):
        from host import prepare_host_sources
        from native import compiler_env
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = prepare_host_sources(ROOT/'upstream/smm2recomp/recomp', root/'host')
            text = (runtime/'services/mii.c').read_text(encoding='utf-8')
            body = text[text.index('void mii_default_charinfo'):text.index('static void static_service')]
            program = root/'refresh.c'
            program.write_text(r'''
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <assert.h>
#include "ipc.h"
#define LOG(...) ((void)0)
#define NET_BACKEND_OCW 1
static int net_backend(void) { return 0; }
''' + body + r'''
static IpcResp call(unsigned cmd, const uint8_t *data, unsigned bytes) {
    IpcReq req = {.cmd=cmd, .data=data, .data_size=bytes};
    IpcResp resp = {0}; database(NULL, &req, &resp); return resp;
}
int main(void) {
    _putenv_s("MK8_MII_CHARINFO", ""); _putenv_s("MK8_MII_FACE", "");
    _putenv_s("MK8_MII_ID", "00112233445566778099aabbccddeeff");
    _putenv_s("MK8_MII_NAME", "Player"); _putenv_s("MK8_MII_COLOR", "3");
    _putenv_s("MK8_MII_GENDER", "0");
    uint8_t saved[0x5c] = {0}, current[0x58];
    assert(mk8_profile_charinfo(current)); memcpy(saved, current, sizeof current);
    assert(mk8_launcher_mii_matches(current));
    current[0x27] ^= 1; assert(!mk8_launcher_mii_matches(current)); current[0x27] ^= 1;
    saved[0x58] = 1;
    IpcResp r = call(5, saved, sizeof saved);
    assert(r.result == 0x67e && r.data_size == 0x58); // unchanged
    assert(!memcmp(r.data, current, sizeof current));
    saved[0x27] = 2;
    r = call(5, saved, sizeof saved);
    assert(!r.result && r.data_size == 0x58 && mk8_charinfo_valid(r.data));
    assert(!memcmp(r.data, current, sizeof current)); // latest appearance, same identity
    r = call(21, saved, 0x58); assert(!r.result && r.data_size == 4 && *(int32_t *)r.data == 0);
    saved[0x58] = 2; assert(call(5, saved, sizeof saved).result == 0x87e);
    saved[0x58] = 1; saved[0x2b] = 1;
    assert(call(5, saved, sizeof saved).result == 0x87e);
    saved[0x2b] = 0; saved[0] ^= 1;
    assert(call(5, saved, sizeof saved).result == 0x87e);
    r = call(21, saved, 0x58); assert(r.result == 0x87e && *(int32_t *)r.data == -1);
    saved[0] ^= 1; saved[0x31] = 255;
    assert(call(5, saved, sizeof saved).result == 0xc87e);
    assert(call(21, saved, 0x58).result == 0xc87e);
    for (unsigned n=0; n<0x5c; n++) assert(call(5, saved, n).result == 0x27e);
    for (unsigned n=0; n<0x58; n++) assert(call(21, saved, n).result == 0x27e);
    assert(call(5, NULL, 0x5c).result == 0x27e);
    memcpy(saved, current, sizeof current); _putenv_s("MK8_MII_ID", "");
    assert(!mk8_launcher_mii_matches(current));
    assert(call(5, saved, sizeof saved).result == 0x87e);
    assert(call(21, saved, 0x58).result == 0x87e);
    return 0;
}
''', encoding='utf-8')
            exe = root/'refresh.exe'
            subprocess.run([str(DEFAULT_COMPILER), 'cc', '-target', 'x86_64-windows-gnu',
                            '-O1', '-UNDEBUG', '-I'+str(runtime), str(program), '-o', str(exe)],
                           env=compiler_env(), check=True, capture_output=True, timeout=120)
            subprocess.run([str(exe)], check=True, capture_output=True, timeout=15)

    def test_simulated_session_boundaries_and_repeated_profile_switches(self):
        from native import compiler_env
        source = (ROOT/'upstream/smm2recomp/recomp/runtime/services/mii.c').read_text(encoding='utf-8')
        default = source[source.index('void mii_default_charinfo'):source.index('static bool one_mii')]
        cycles = int(os.environ.get('MK8_SIMULATION_CYCLES', '20000'))
        self.assertTrue(1 <= cycles <= 1000000)
        with tempfile.TemporaryDirectory(prefix='mk8-simulation-') as directory:
            root = Path(directory)
            program = root/'simulation.c'
            program.write_text('#include <stdint.h>\n#include <stdbool.h>\n#include <stdlib.h>\n#include <string.h>\n#include <stdio.h>\n#include <assert.h>\n'
                               + default + '\n#include "mii/local_mii.inc"\n'
                               + (ROOT/'tests/fixtures/mii_simulation.c').read_text(encoding='utf-8'), encoding='utf-8')
            exe = root/'simulation.exe'
            subprocess.run([str(DEFAULT_COMPILER), 'cc', '-target', 'x86_64-windows-gnu', '-O1', '-UNDEBUG',
                            '-g', '-I'+str(ROOT/'runtime/mk8'), str(program), '-o', str(exe)],
                           env=compiler_env(), check=True, capture_output=True, timeout=120)
            result = subprocess.run([str(exe), str(cycles)], check=True, capture_output=True, text=True, timeout=180)
            report = json.loads(result.stdout)
            self.assertEqual(report['cycles'], cycles)
            self.assertEqual(report['requests'], 10112 + 3*cycles)
            self.assertEqual(report['invalid_fields_rejected'], 50)
            self.assertFalse(report['gameplay_verified'])

    def test_model_archive_mount_uses_only_configured_mii_directory(self):
        from host import prepare_host_sources
        from native import compiler_env
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory)
            runtime=prepare_host_sources(ROOT/'upstream/smm2recomp/recomp',out/'host')
            text=(runtime/'services/fs.c').read_text(encoding='utf-8')
            start=text.index('static Service *open_data_storage(')
            body=text[start:text.index('// ------------------------------------------------------------------ host-directory filesystem',start)]
            source=out/'mount.c'
            source.write_text(r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
typedef struct { int nfiles; } RomfsIndex;
typedef struct { void *state; } Service;
static char mounted[4096];
static int calls;
#define LOG(...) ((void)0)
static void data_storage(void) {}
static int romfs_index(const char *dir, void *unused, RomfsIndex *ix, char *why, size_t n) {
    snprintf(mounted,sizeof mounted,"%s",dir); calls++; ix->nfiles=6; return 1;
}
static Service *service_new(const char *n,void (*fn)(void),void *state) {
    static Service s; s.state=state; return &s;
}
// (toolchain/dlc.py declares this before the extracted function; neither title here is the DLC's)
#include "mk8_romfs_paths.h"
static int mk8_dlc_storage_path(uint64_t title,char *path,size_t size) { return 0; }
''' + body + r'''
int main(int argc,char **argv) {
    assert(argc==2); _putenv_s("MK8_MII_RESOURCE_DIR",argv[1]);
    assert(!open_data_storage(0x0100000000000806ull)); // not redirected to the Mii archive
    assert(calls==0);
    assert(open_data_storage(0x0100000000000802ull));
    assert(calls==1 && !strcmp(mounted,argv[1]));
    assert(open_data_storage(0x0100000000000802ull) && calls==1); // reuse index
    return 0;
}
''',encoding='utf-8')
            exe=out/'mount.exe'
            subprocess.run([str(DEFAULT_COMPILER),'cc','-target','x86_64-windows-gnu','-O1','-UNDEBUG','-I'+str(runtime),str(source),'-o',str(exe)],check=True,env=compiler_env(),capture_output=True)
            subprocess.run([str(exe),str(out)],cwd=out,check=True,timeout=15)

    def test_editor_persists_profile_and_cancel_preserves_it(self):
        source = (ROOT/'upstream/smm2recomp/recomp/runtime/services/mii.c').read_text(encoding='utf-8')
        default = source[source.index('void mii_default_charinfo'):source.index('static bool one_mii')]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            program = root/'editor.c'
            program.write_text('''#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <assert.h>
#define LOG(...) ((void)0)
'''+default+'''
#include "mii/local_mii.inc"
#include "mii/mii_editor.inc"
#include <bcrypt.h>
bool mk8_random(void *buffer, size_t size) {  // (runtime/mk8/services/csrng.c needs the HLE headers)
 return BCryptGenRandom(NULL, buffer, (ULONG)size, BCRYPT_USE_SYSTEM_PREFERRED_RNG) == 0;
}
static int confirm=1;
static int opened;
void mk8_open_mii_menu(void) { opened++; }
void menu_keyboard_title(const char *t) {}
void menu_notice(const char *t,double s) {}
int menu_keyboard_run(const char *i,int n,char *o,int cap) { snprintf(o,cap,"Jo\\xc3\\xa3o");return confirm; }
int main(int argc,char **argv) {
 assert(argc==2);_putenv_s("MK8_MII_PROFILE_PATH",argv[1]);
 _putenv_s("MK8_MII_ID","00112233445566778099aabbccddeeff");
 _putenv_s("MK8_MII_NAME","Player");_putenv_s("MK8_MII_COLOR","3");_putenv_s("MK8_MII_GENDER","0");
 uint8_t out[0x80], info[0x58];
 _putenv_s("MK8_MII_FACE","040203050201015a2d");
 assert(mk8_mii_editor(4,out)==0x80 && out[0]==0);
 assert(mk8_profile_charinfo(info) && !memcmp(info,out+4,0x58));
 assert(info[0x2e]==4 && info[0x31]==12 && info[0x29]==90 && info[0x4f]==1);
 assert(info[16]=='J' && info[20]==0xe3 && info[0x27]==3 && mk8_mii_updated);
 assert(!mk8_mii_save_name("",info));assert(!mk8_mii_save_name("           ",info));
 assert(!mk8_mii_save_name("12345678901",info));assert(!mk8_mii_save_name("A\\nB",info));
 confirm=0;assert(mk8_mii_editor(4,out)==0x80 && out[0]==1);
 assert(mk8_mii_editor(2,out)==0x20 && out[0]==1);
 assert(mk8_profile_charinfo(info) && info[16]=='J');
 _putenv_s("MK8_MII_MENU_SIGNAL","fixture");
 assert(mk8_mii_editor(4,out)==0x80 && out[0]==1 && opened==1);
 assert(mk8_profile_charinfo(info) && info[16]=='J');
 return 0;
}
''', encoding='utf-8')
            exe = root/'editor.exe'
            env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(ROOT/'local/native-tools/cache'))
            from host import DEPS  # the editor validates names with SDL_StepUTF8
            subprocess.run([str(DEFAULT_COMPILER), 'cc', '-target', 'x86_64-windows-gnu', '-O2', '-UNDEBUG', '-I'+str(ROOT/'runtime/mk8'),
                            '-I'+str(DEPS/'include'), str(program), str(DEPS/'lib/libSDL3.dll.a'), '-lbcrypt', '-o', str(exe)], env=env, check=True)
            profile = root/'mii-profile.json'
            subprocess.run([str(exe), str(profile)], check=True,
                           env=dict(os.environ, PATH=str(DEPS/'bin') + os.pathsep + os.environ['PATH']))
            stored = json.loads(profile.read_text())
            self.assertEqual({k:stored['appearance'][k] for k in ['name','color','gender']}, {'name': 'Jo\u00e3o', 'color': 3, 'gender': 0})
            self.assertEqual(stored['appearance']['face'], {'skin':4,'shape':2,'hair':3,'hair_color':5,'eyes':2,'eye_color':1,'glasses':True,'height':90,'build':45})
            self.assertEqual(stored['id'], list(bytes.fromhex('00112233445566778099aabbccddeeff')))
            subprocess.run([str(exe), str(profile)], check=True)  # atomic replacement on Windows
            self.assertEqual(json.loads(profile.read_text()), stored)

    def test_profile_overlays_valid_identity_and_rejects_invalid_fields(self):
        source = (ROOT/'upstream/smm2recomp/recomp/runtime/services/mii.c').read_text(encoding='utf-8')
        default = source[source.index('void mii_default_charinfo'):source.index('static bool one_mii')]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            program = root/'mii.c'
            program.write_text('''#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
'''+default+'''
#include "mii/local_mii.inc"
int main(void) {
 uint8_t out[0x58], again[0x58];
 _putenv_s("MK8_MII_FACE", "");
 _putenv_s("MK8_MII_ID", "");assert(!mk8_profile_charinfo(out));
 _putenv_s("MK8_MII_ID", "00112233445566778099aabbccddeeff");
 _putenv_s("MK8_MII_NAME", "Luigi");_putenv_s("MK8_MII_COLOR", "3");_putenv_s("MK8_MII_GENDER", "0");
 assert(mk8_profile_charinfo(NULL));assert(mk8_profile_charinfo(out));assert(mk8_profile_charinfo(again));
 assert(!memcmp(out,again,sizeof out));
 _putenv_s("MK8_MII_FACE","ff0203050201015a2d");assert(!mk8_profile_charinfo(out));
 _putenv_s("MK8_MII_FACE","040203050201015a2d");assert(mk8_profile_charinfo(out));assert(out[0x2e]==4 && out[0x31]==12);
 _putenv_s("MK8_MII_FACE","");assert(mk8_profile_charinfo(out));assert(out[0x27]==3 && out[0x28]==0);
 assert(out[16]=='L' && out[18]=='u' && out[8]==0x80 && out[15]==0xff);
 uint8_t list[7*0x5c+4];memset(list,0xcc,sizeof list);
 assert(mk8_mii_count(1,true)==1 && mk8_mii_count(2,true)==6 && mk8_mii_count(3,true)==7);
 assert(mk8_mii_count(1,false)==0 && mk8_mii_count(0,true)==0);
 assert(mk8_mii_get(list,7*0x5c,0x5c,3,true)==7);
 assert(!memcmp(list,out,0x58) && list[0x58]==0);
 for(int i=1;i<7;i++)assert(list[i*0x5c+0x58]==1 && list[i*0x5c+15]==7+i-1);
 assert(list[7*0x5c]==0xcc);
 memset(list,0xcc,sizeof list);assert(mk8_mii_get(list,0x57,0x58,3,true)==0 && list[0]==0xcc);
 assert(mk8_mii_get(list,0x58,0x58,2,true)==1 && list[0x58]==0xcc);
 _putenv_s("MK8_MII_COLOR", "12");assert(!mk8_profile_charinfo(out));
 _putenv_s("MK8_MII_COLOR", "3x");assert(!mk8_profile_charinfo(out));
 _putenv_s("MK8_MII_COLOR", "11");_putenv_s("MK8_MII_GENDER", "2");assert(!mk8_profile_charinfo(out));
 _putenv_s("MK8_MII_GENDER", "1");assert(mk8_profile_charinfo(out));assert(out[0x28]==1 && out[0x27]==11);
 _putenv_s("MK8_MII_ID", "00112233445566770099aabbccddeeff");assert(!mk8_profile_charinfo(out));
 _putenv_s("MK8_MII_ID", "0011");assert(!mk8_profile_charinfo(out));
 mii_default_charinfo(again,"Imported"); again[0x31]=131; again[0x32]=99;
 char encoded[0x58*2+1];
 for(int i=0;i<0x58;i++)snprintf(encoded+2*i,3,"%02x",again[i]);
 _putenv_s("MK8_MII_CHARINFO",encoded);
 assert(mk8_profile_charinfo(out) && !memcmp(out,again,0x58));
 assert(mk8_mii_get(list,sizeof list,0x5c,1,true)==1 && !memcmp(list,again,0x58));
 encoded[0x31*2]='f'; encoded[0x31*2+1]='f';
 _putenv_s("MK8_MII_CHARINFO",encoded); assert(!mk8_profile_charinfo(out));
 _putenv_s("MK8_MII_CHARINFO","00"); assert(!mk8_profile_charinfo(out));
 /* On Infinity the Mii is named after the gamertag, cut to 10 characters; the rest of it stays the player's. */
 _putenv_s("MK8_MII_CHARINFO",encoded); encoded[0x31*2]='8'; encoded[0x31*2+1]='3';
 _putenv_s("MK8_MII_CHARINFO",encoded);
 _putenv_s("MK8_INFINITY_GAMERTAG","Halochist8742");
 assert(mk8_profile_charinfo(out) && !memcmp(out,again,0x10) && !memcmp(out+0x26,again+0x26,0x58-0x26));
 static const char cut[]="Halochist8";
 for(int i=0;i<10;i++)assert(out[0x10+2*i]==(uint8_t)cut[i] && out[0x11+2*i]==0);
 assert(!out[0x24] && !out[0x25] && mk8_charinfo_valid(out));
 assert(mk8_mii_get(list,sizeof list,0x5c,1,true)==1 && !memcmp(list,out,0x58));
 _putenv_s("MK8_INFINITY_GAMERTAG","Ana");assert(mk8_profile_charinfo(out) && out[0x10]=='A' && out[0x14]=='a' && !out[0x16]&&!out[0x17]);
 _putenv_s("MK8_MII_CHARINFO","00");_putenv_s("MK8_MII_ID","");  /* no profile: the stand-in is named after it too */
 assert(mk8_mii_get(list,sizeof list,0x5c,1,true)==1 && list[0x10]=='A' && list[0x12]=='n' && !list[0x16]);
 _putenv_s("MK8_INFINITY_GAMERTAG","bad name"); assert(mk8_mii_get(list,sizeof list,0x5c,1,true)==1 && list[0x10]=='P');
 _putenv_s("MK8_INFINITY_GAMERTAG",""); _putenv_s("MK8_MII_CHARINFO",encoded);
 assert(mk8_profile_charinfo(out) && out[0x10]=='I');  /* elsewhere, the Mii's own name */
 return 0;
}
''', encoding='utf-8')
            exe = root/'mii.exe'
            env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(ROOT/'local/native-tools/cache'))
            subprocess.run([str(DEFAULT_COMPILER), 'cc', '-target', 'x86_64-windows-gnu', '-O2', '-UNDEBUG', '-I'+str(ROOT/'runtime/mk8'), str(program), '-o', str(exe)], env=env, check=True)
            subprocess.run([str(exe)], check=True)
