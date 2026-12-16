"""Design Debug settings modules keep real isolated settings and contextual previews."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]

# Infinity points at a closed local port: no test reaches the real services.
os.environ["MK8_INFINITY_ACCOUNTS"] = os.environ["MK8_INFINITY_DIRECTORY"] = "http://127.0.0.1:9"


@unittest.skipUnless(os.environ.get('MK8_TEST_DESIGN') == '1', 'Requires the debug launcher')
class SettingsModulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mk8-settings-design-')
        self.local = Path(self.temp.name)
        user = self.local/'user-no-mii'
        (user/'save').mkdir(parents=True)
        (user/'mk8d.ini').write_text('future_setting = preserve\ntheme = Default\n', encoding='utf-8')
        (user/'save/marker').write_bytes(b'keep-save')
        env = os.environ.copy()
        if self._testMethodName == 'test_discord_presence_unavailable_without_id':
            env['MK8_DISCORD_APP_ID'] = '0'  # (turns off the project's default application)
        else:
            env.pop('MK8_DISCORD_APP_ID', None)
        if env.get('MK8_TEST_EMBEDDED') == '1':
            env.pop('MK8_WEB_ROOT', None)
        else:
            env['MK8_WEB_ROOT'] = str(ROOT/'apps/launcher/web')
        env.pop('MK8_SPLITSCREEN_60FPS', None)
        self.process = subprocess.Popen([os.environ['MK8_LAUNCHER_EXE'], '--headless', '--data-dir', str(self.local)],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        self.addCleanup(self.stop_launcher)  # (also when setUp fails: tearDown would not run, and the launcher stayed)
        deadline = time.monotonic()+20
        while not (self.local/'launcher.json').is_file():
            self.assertIsNone(self.process.poll())
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.05)
        self.url = json.loads((self.local/'launcher.json').read_text())['url']
        self.page = self.browser.new_page(locale='pt-BR', viewport={'width':1440, 'height':1000})
        self.errors = []
        self.page.on('pageerror', lambda error:self.errors.append(str(error)))
        self.page.on('console', lambda msg:self.errors.append(msg.text) if 'Content Security Policy' in msg.text else None)
        self.page.goto(self.url+'/#settings')
        expect(self.page.locator('#config-field-theme')).to_be_visible()
        expect(self.page.locator('#config-field-theme')).to_be_enabled()

    def tearDown(self):
        try:
            self.assertEqual(self.errors, [])
            self.assertEqual((self.local/'user-no-mii/save/marker').read_bytes(), b'keep-save')
        finally:
            self.page.close()

    def stop_launcher(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=10)
        self.temp.cleanup()

    def shot(self, name):
        folder = ROOT/'local/screenshots'
        folder.mkdir(parents=True, exist_ok=True)
        self.page.screenshot(path=str(folder/f'config-{name}.png'), full_page=True, animations='disabled')

    def test_open_launcher_follows_game_writes_and_preserves_an_unsaved_edit(self):
        ini = self.local / 'user-no-mii/mk8d.ini'
        page = self.page
        mode = page.locator('#config-field-upscaler')
        ini.write_text('resolution = 75%\nupscaler = fsr3\nshow_fps = 1\n', encoding='utf-8')
        expect(mode).to_have_value('fsr3')
        expect(page.locator('#config-field-show_fps')).to_be_checked()
        page.locator('#config-field-resolution').select_option('50%')
        ini.write_text('resolution = 25%\nupscaler = bilinear\nshow_fps = 0\n', encoding='utf-8')
        page.evaluate('refresh()')
        expect(page.locator('#config-field-resolution')).to_have_value('50%')
        page.locator('#settings-save').click()
        expect(mode).to_have_value('bilinear')
        self.assertIn('resolution = 50%', ini.read_text())
        page.locator('[data-tab="play"]').click()
        ini.write_text(ini.read_text()+'\nlanguage = fr\n', encoding='utf-8')
        expect(page.locator('#play-game-language')).to_have_value('fr')

    def test_game_restart_and_exit_lock_and_sync_settings(self):
        page = self.page
        ini = self.local / 'user-no-mii/mk8d.ini'
        status = page.evaluate("api('status')")
        page.route('**/api/status', lambda route: route.fulfill(json={'ok': True, 'data': status}))
        theme = page.locator('#config-field-theme')
        fps = page.locator('#config-field-show_fps')
        fields = page.locator('#settings-fields')
        theme.select_option('Neon')
        page.locator('#config-field-aspect').select_option('ultrawide')
        status['game_pid'] = 127
        page.evaluate('refresh()')
        expect(fields).to_have_css('opacity', '0.6')
        expect(theme).to_be_disabled()
        expect(page.locator('#settings-save')).to_be_disabled()
        expect(page.locator('#settings-reload')).to_have_count(0)
        page.locator('#config-tab-launcher').click()
        expect(page.locator('#launcher-color')).to_be_enabled()
        expect(page.locator('#settings-actions')).to_be_hidden()
        page.locator('#config-tab-video').click()
        ini.write_text('theme = Default\naspect = unlocked\nshow_fps = 1\n', encoding='utf-8')
        expect(fps).not_to_be_checked()
        status['game_pid'] = 128
        page.evaluate('refresh()')
        expect(fps).to_be_checked()
        expect(page.locator('#config-field-aspect')).to_have_value('unlocked')
        expect(theme).to_have_value('Neon')
        expect(theme).to_be_disabled()
        ini.write_text('theme = Default\naspect = unlocked\nshow_fps = 0\n', encoding='utf-8')
        status['game_pid'] = None
        page.evaluate('refresh()')
        expect(fps).not_to_be_checked()
        expect(theme).to_be_enabled()
        expect(theme).to_have_value('Neon')
        expect(page.locator('#settings-save')).to_be_enabled()
        self.save_settings()
        self.assertIn('theme = Neon', ini.read_text())

    def test_settings_footer_reserves_space_and_desktop_preview_sticks(self):
        page = self.page
        page.set_viewport_size({'width': 1280, 'height': 620})
        expect(page.locator('#config-preview')).to_have_css('position', 'sticky')
        for width in (1280, 390):
            page.set_viewport_size({'width': width, 'height': 620})
            page.locator('main').evaluate('main => main.scrollTop = main.scrollHeight')
            expect(page.locator('main')).to_have_css('overflow-y', 'auto')
            for selector in ('#settings-fields', '.config-workspace', '#config-preview'):
                expect(page.locator(selector)).to_have_css('overflow-y', 'visible')
            positions = page.evaluate("""() => {
                const main = document.querySelector('main').getBoundingClientRect();
                const footer = document.querySelector('#settings-actions').getBoundingClientRect();
                return [main.bottom, footer.top, footer.bottom, innerHeight];
            }""")
            self.assertAlmostEqual(positions[0], positions[1], delta=1)
            self.assertAlmostEqual(positions[2], positions[3], delta=1)
        expect(page.locator('#config-preview')).to_have_css('position', 'static')
        page.locator('[data-tab="play"]').click()
        expect(page.locator('#settings-actions')).to_be_hidden()

    def test_single_volume_slider_preserves_fractional_value_on_unrelated_save(self):
        page = self.page
        ini = self.local / 'user-no-mii/mk8d.ini'
        ini.write_text('volume = 0.734\nreverb = 1\n', encoding='utf-8')
        page.locator('#config-sub-audio').click()
        volume = page.locator('#config-field-volume')
        expect(page.locator('#settings-fields input[type=range]:visible')).to_have_count(1)
        expect(volume).to_have_value('73')
        expect(volume).to_have_attribute('aria-valuetext', '73%')
        expect(volume).to_have_attribute('max', '200')
        page.locator('#config-field-reverb').uncheck()
        self.save_settings()
        self.assertIn('volume = 0.734', ini.read_text())
        volume.press('ArrowRight')
        expect(volume).to_have_attribute('aria-valuetext', '74%')
        self.save_settings()
        self.assertIn('volume = 0.74', ini.read_text())

    def test_settings_descriptions_are_linked_and_translated(self):
        page = self.page
        missing = page.locator('#settings-groups article [data-key]').evaluate_all("""fields =>
            fields.filter(field => !document.getElementById(field.getAttribute('aria-describedby'))?.textContent.trim())
                  .map(field => field.dataset.key)
        """)
        self.assertEqual(missing, [])
        page.locator('#language').select_option('en')
        expect(page.locator('#config-field-bloom')).to_have_accessible_description('Adds a glow around bright objects.')
        page.locator('#language').select_option('es')
        expect(page.locator('#config-field-bloom')).to_have_accessible_description('Añade un halo alrededor de los objetos brillantes.')
        page.locator('#config-sub-controls').click()
        page.locator('summary').filter(has_text='Asignación del mando').click()
        expect(page.locator('#config-field-bind_pad_a-binding')).to_have_accessible_description(
            'Elige una acción y pulsa el nuevo botón del mando.')

    def test_experimental_eight_players_toggle_saves_and_survives_reload(self):
        page = self.page
        toggle = page.locator('#config-field-eight_players')
        expect(toggle).to_be_hidden()
        page.locator('#config-sub-experimental').click()
        expect(toggle).to_be_visible()
        expect(toggle).to_be_enabled()
        expect(toggle).not_to_be_checked()
        expect(page.locator('#settings-groups .settings-group:visible')).to_have_count(1)
        expect(toggle).to_have_accessible_description(
            'Ativa a tela dividida local experimental para 5 a 8 jogadores na próxima abertura do jogo.')
        toggle.check()
        self.save_settings()
        ini = self.local/'user-no-mii/mk8d.ini'
        self.assertIn('eight_players = 1', ini.read_text())
        self.shot('experimental-eight-players')
        page.reload()
        page.locator('#config-sub-experimental').click()
        expect(toggle).to_be_checked()
        page.locator('#language').select_option('en')
        expect(page.locator('#config-sub-experimental')).to_have_text('Experimental')
        expect(toggle).to_have_accessible_name('5–8 player local split-screen')
        expect(toggle).to_have_accessible_description(
            'Enables experimental 5–8 player local split-screen the next time the game opens.')
        page.locator('#language').select_option('es')
        expect(toggle).to_have_accessible_name('Pantalla dividida local para 5–8 jugadores')

    def save_settings(self):
        # The button also disables while the POST is in flight; reloading then can cancel the save.
        with self.page.expect_response(lambda r: r.url.endswith('/api/settings') and r.request.method=='POST') as response:
            self.page.locator('#settings-save').click()
        result = response.value.json()
        self.assertTrue(result['ok'], result)
        expect(self.page.locator('#settings-save')).to_be_disabled()

    def test_theme_screenshots_follow_drafts_and_saved_selection(self):
        page = self.page
        theme = page.locator('#config-field-theme')
        image = page.locator('#config-theme-screenshot')
        ini = self.local/'user-no-mii/mk8d.ini'
        choices = ['Native','Neon','Glacier','Ember']
        self.assertEqual(theme.locator('option').evaluate_all('options => options.map(o => o.value)'),choices)
        for choice in choices:
            theme.select_option(choice)
            expect(image).to_be_visible()
            expect(image).to_have_attribute('src',f'/menu-themes/{choice.lower()}.webp')
            size = image.evaluate('async img => { await img.decode(); return [img.naturalWidth,img.naturalHeight]; }')
            self.assertEqual(size,[1280,720])
            expect(page.locator('#config-preview')).to_be_visible()
            self.assertIn('theme = Default',ini.read_text())
        page.reload()
        expect(image).to_have_attribute('src','/menu-themes/native.webp')
        theme.select_option('Ember')
        self.save_settings()
        page.reload()
        expect(image).to_have_attribute('src','/menu-themes/ember.webp')
        for lang,label,alt in [('en','Game screenshot','Video menu with the Ember theme.'),
                               ('es','Captura del juego','Menú de vídeo con el tema Ascua.'),
                               ('pt-BR','Captura do jogo','Menu de vídeo no tema Brasa.')]:
            page.locator('#language').select_option(lang)
            expect(page.locator('#config-preview-kind')).to_have_text(label)
            expect(image).to_have_accessible_name(alt)
        for width in (1440,390):
            page.set_viewport_size({'width':width,'height':844})
            image.scroll_into_view_if_needed()
            box = image.bounding_box()
            self.assertGreater(box['width'],200)
            self.assertAlmostEqual(box['width']/box['height'],16/9,delta=.01)
            self.assertGreaterEqual(box['x'],0)
            self.assertLessEqual(box['x']+box['width'],width)
        page.locator('#config-field-aspect').focus()
        expect(image).to_have_attribute("src", "/settings-previews/aspect-original.webp")

        ini.unlink()
        page.reload()
        expect(theme).to_have_value('Native')
        expect(image).to_have_attribute('src','/menu-themes/native.webp')
        self.assertFalse(ini.exists())

        ini.write_text('theme = constructor\n', encoding='utf-8')
        page.reload()
        expect(image).to_have_attribute('src','/menu-themes/native.webp')
        expect(image).to_have_accessible_name('Menu de vídeo no tema Nativo.')
        self.assertIn('theme = constructor',ini.read_text())

    def test_native_theme_migrates_existing_opt_in_and_allows_an_explicit_change(self):
        path = self.local/'debug-options.json'
        debug = {'graphics_capture':True, 'audio_recording':True}
        path.write_text(json.dumps({**debug, 'native_settings':True}), encoding='utf-8')
        ini = self.local/'user-no-mii/mk8d.ini'
        original = ini.read_bytes()
        page = self.page
        page.reload()
        theme = page.locator('#config-field-theme')
        expect(theme).to_have_value('Native')
        expect(page.locator('#config-theme-screenshot')).to_have_attribute('src','/menu-themes/native.webp')
        expect(page.locator('#debug-settings')).to_have_count(0)
        self.assertEqual(ini.read_bytes(), original)
        self.assertTrue(json.loads(path.read_text())['native_settings'])
        for language, label in [('en','Native'), ('es','Nativo')]:
            page.locator('#language').select_option(language)
            expect(theme.locator('option:checked')).to_have_text(label)
        for choice in ('Neon','Native','Glacier'):
            theme.select_option(choice)
            self.save_settings()
            page.reload()
            expect(theme).to_have_value(choice)
            self.assertIn('theme = '+choice, ini.read_text())
            self.assertIn('future_setting = preserve', ini.read_text())
            self.assertEqual(json.loads(path.read_text()), debug)
        page.set_viewport_size({'width':390,'height':844})
        self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))

    def test_native_theme_save_failure_keeps_draft_for_retry(self):
        page = self.page
        theme = page.locator('#config-field-theme')
        theme.select_option('Ember')
        def reject(route):
            if route.request.method == 'POST':
                route.fulfill(status=500,json={'ok':False,'error':'Fixture write failure'})
            else:
                route.continue_()
        page.route('**/api/settings',reject)
        page.locator('#settings-save').click()
        expect(page.get_by_text('Fixture write failure',exact=True)).to_be_visible()
        expect(theme).to_have_value('Ember')
        expect(page.locator('#settings-save')).to_be_enabled()
        self.assertIn('theme = Default',(self.local/'user-no-mii/mk8d.ini').read_text())
        page.unroute('**/api/settings',reject)
        self.save_settings()
        page.reload()
        expect(theme).to_have_value('Ember')
        self.assertFalse((self.local/'debug-options.json').exists())

    def test_old_candidate_keeps_native_selected_when_other_settings_change(self):
        from hashlib import sha256
        layout = self.local/'test-layout'
        layout.write_bytes(b'synthetic')
        record = {'path':str(layout),'bytes':9,'sha256':sha256(b'synthetic').hexdigest()}
        candidate = {'schema':2,'identity':'test','profile':'mk8d-smm2-experimental','gameplay_verified':False,
                     'executable':record,'files':{'settings-layout':record},'data_root':str(self.local),'shader_root':str(self.local)}
        (self.local/'candidate.json').write_text(json.dumps(candidate))
        debug = self.local/'debug-options.json'
        debug.write_text(json.dumps({'graphics_capture':True,'audio_recording':False,'native_settings':True}))
        ini = self.local/'user-no-mii/mk8d.ini'
        ini.write_text('theme = NES\n')
        page = self.page
        page.reload()
        theme = page.locator('#config-field-theme')
        expect(theme).to_have_value('Native')
        page.locator('#config-field-show_fps').check()
        self.save_settings()
        token = {'X-MK8-Token':page.locator('meta[name="mk8-token"]').get_attribute('content')}
        full = page.request.get(self.url+'/api/settings',headers=token).json()['data']['values']
        full['volume'] = '1.5'
        result = page.request.post(self.url+'/api/settings',headers=token,data=full).json()
        self.assertTrue(result['ok'],result)
        self.assertIn('theme = NES',ini.read_text())
        self.assertTrue(json.loads(debug.read_text())['native_settings'])
        candidate['menu_themes_supported'] = True
        (self.local/'candidate.json').write_text(json.dumps(candidate))
        saved = ini.read_bytes(),debug.read_bytes()
        theme.select_option('Glacier')
        page.locator('#settings-save').click()
        expect(page.locator('#notice')).to_contain_text('Atualize a build do jogo para usar as novas cores')
        self.assertEqual((ini.read_bytes(),debug.read_bytes()),saved)

    def test_linux_video_settings_link_to_fsr_controls(self):
        page = self.page
        link = page.locator('#graphics-linux-fsr')
        if os.name == 'nt':
            expect(link).to_be_hidden()
        resolution = page.locator('#config-field-resolution')
        resolution.select_option('50%')

        def linux_status(route):
            response = route.fetch()
            status = response.json()
            status['data']['platform'] = 'linux'
            route.fulfill(response=response, json=status)

        page.route('**/api/status', linux_status)
        page.evaluate('() => refresh()')
        expect(link).to_be_visible(timeout=2000)
        expect(resolution).to_have_value('50%')
        # (Playwright does not report an <option> as disabled while its <select> is enabled.)
        fsr4 = page.locator('#config-field-upscaler option[value="fsr4"]')
        expect(fsr4).to_have_js_property('disabled', True)
        expect(fsr4).to_have_js_property('hidden', True)
        link.click()
        expect(page.locator('#fsr-upscaling')).to_be_visible()
        expect(page.locator('[data-tab="fsr"]')).to_have_attribute('aria-selected', 'true')

    def test_upscaler_hint_flags_resolutions_without_upscaling(self):
        page = self.page
        hint = page.locator('#upscale-hint')
        decide = "([mode, res, h]) => upscaleHint(mode, res, h)"
        self.assertEqual(page.evaluate(decide, ['fsr1', '1', 1080]), '')  # (the default spatial upscaler)
        self.assertEqual(page.evaluate(decide, ['dlss', '50%', 1080]), '')
        self.assertEqual(page.evaluate(decide, ['fsr3', '1', 2160]), '')  # 1080p on a 4K screen upscales
        self.assertIn('1080p', page.evaluate(decide, ['dlss', '1', 1080]))
        self.assertIn('2160p', page.evaluate(decide, ['fsr4', '2', 1440]))
        self.assertIn('suaviza', page.evaluate(decide, ['fsr3', 'match', 1440]))
        expect(hint).to_be_hidden()
        def choose(key, value):
            page.evaluate("""([key, value]) => { const s = document.querySelector(`[data-key="${key}"]`);
                s.value = value; s.dispatchEvent(new Event('change', {bubbles: true})); }""", [key, value])
        choose('upscaler', 'dlss')
        choose('resolution', '1')  # the 1000 px test screen is below 1080p
        expect(hint).to_be_visible()
        expect(hint).to_contain_text('1080p')
        choose('resolution', '75%')
        expect(hint).to_be_hidden()

    def test_keyboard_focus_is_visible_on_tabs_and_option_cards(self):
        # (#143) Controllers usually reach the launcher as keyboard input (Steam Input).
        page = self.page
        accent = page.evaluate("() => getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()")
        def ring(selector):
            return page.locator(selector).evaluate("el => { const s = getComputedStyle(el); return [s.outlineStyle, s.outlineWidth, s.outlineColor]; }")
        page.locator('[data-tab="online"], [data-tab="session"]').first.focus()
        page.keyboard.press('Shift+Tab'); page.keyboard.press('Tab')
        style, width, color = ring('.nav .tab:focus-visible')
        self.assertEqual((style, width), ('solid', '2px'))
        self.assertEqual(color, page.evaluate("c => { const d = document.createElement('i'); d.style.color = c; document.body.append(d); const v = getComputedStyle(d).color; d.remove(); return v; }", accent))
        page.locator('[data-tab="install"]').click()
        page.locator('#source-packages').focus()
        page.keyboard.press('Shift+Tab'); page.keyboard.press('Tab')
        expect(page.locator('#source-packages')).to_be_focused()
        style, width, _ = ring('label.game-source-option:has(#source-packages)')
        self.assertEqual((style, width), ('solid', '2px'))

    def test_online_page_shows_nextendo_ping(self):
        # (#283) The launcher measures the connect time; the page only reports it.
        page = self.page
        status = page.evaluate("api('status')")
        status['nextendo_available'] = True
        page.route('**/api/status', lambda route: route.fulfill(json={'ok': True, 'data': status}))
        page.evaluate("refresh()")
        answers = [{'game_ms': None, 'account_ms': None, 'measured': False, 'running': True},
                   {'game_ms': 42, 'account_ms': 31, 'measured': True, 'running': False}]
        page.route('**/api/nextendo/ping', lambda route: route.fulfill(
            json={'ok': True, 'data': answers.pop(0) if len(answers) > 1 else answers[0]}))
        page.locator('[data-tab="session"]').click()
        page.locator('#online-nextendo').click()
        ping = page.locator('#nextendo-ping')
        expect(ping).to_have_text('Ping do servidor de jogo: 42 ms · contas: 31 ms', timeout=5000)
        expect(ping).to_have_attribute('data-quality', 'good')

    def test_optional_graphics_component_requires_reading_and_acceptance(self):
        page = self.page
        caps = {'gpu':'Radeon test GPU', 'rdna4':False, 'rtx':False, 'amd':False,
                'nvidia':False, 'versions':[]}
        installs = []
        def install(route):
            installs.append(route.request.post_data_json)
            caps.update(amd=True, versions=['3.1.6'])
            route.fulfill(json={'ok':True, 'data':{'running':True}})
        page.route('**/api/graphics', lambda route: route.fulfill(json={'ok':True, 'data':{'caps':caps, 'running':False}}))
        page.route('**/api/graphics/license', lambda route: route.fulfill(json={'ok':True, 'data':{'text':'Test component license'}}))
        page.route('**/api/graphics/install', install)
        page.locator('#config-tab-launcher').click()
        page.locator('button[data-tab="play"]').click()
        page.locator('button[data-tab="settings"]').click()
        page.locator('#config-tab-video').click()
        expect(page.locator('#config-field-upscaler')).to_be_visible()
        expect(page.locator('#graphics-gpu')).to_contain_text(caps['gpu'])
        scaler = page.locator('#config-field-upscaler')
        expect(scaler.locator('option[value="dlss"]')).to_have_js_property('disabled', True)
        expect(scaler.locator('option[value="fsr4"]')).to_have_js_property('disabled', True)
        scaler.select_option('fsr3')
        expect(page.locator('#settings-save')).to_be_disabled()
        expect(page.locator('#graphics-install')).to_be_disabled()
        page.locator('#graphics-license').click()
        expect(page.locator('#graphics-license-text')).to_have_text('Test component license')
        self.assertEqual(installs, [])
        page.locator('#graphics-consent').check()
        page.locator('#graphics-install').click()
        expect(page.locator('#settings-save')).to_be_enabled()
        self.assertEqual(installs, [{'vendor':'amd', 'accept_terms':True}])

    def test_upgrade_from_earlier_runtime_with_same_launcher_version(self):
        page = self.page
        status = page.evaluate("api('status')")
        version = status['version']
        (self.local/'built-with.json').write_text(json.dumps({'version':version}))
        host = Path(status['root'])/'prebuilt/host/manifest.json'
        candidate = {'schema':2, 'identity':'test', 'profile':'mk8d-smm2-experimental',
                     'executable':{'path':'old.exe', 'sha256':'0'*64, 'bytes':1},
                     'files':{}, 'data_root':'.', 'shader_root':'.', 'gameplay_verified':False,
                     'dlc_supported':True, 'nextendo_supported':True,
                     'menu_themes_supported':True, 'menu_light_themes_supported':True, 'native_menu_palettes':True,
                     'direct_lan_guest_supported':True, 'infinity_supported':True}
        path = self.local/'candidate.json'
        path.write_text(json.dumps(candidate))
        self.assertTrue(page.evaluate("api('status')")['candidate_stale'])
        if host.is_file():
            candidate['executable']['sha256'] = json.loads(host.read_text())['files']['mk8drecomp.exe']
            path.write_text(json.dumps(candidate))
            self.assertTrue(page.evaluate("api('status')")['candidate_stale'])
        candidate['executable']['sha256'] = '1'*64
        candidate['temporal_upscaling_supported'] = True
        path.write_text(json.dumps(candidate))
        self.assertTrue(page.evaluate("api('status')")['candidate_stale'])
        candidate['romfs_long_paths_supported'] = True
        path.write_text(json.dumps(candidate))
        self.assertTrue(page.evaluate("api('status')")['candidate_stale'])
        candidate['nextendo_session_supported'] = True
        path.write_text(json.dumps(candidate))
        self.assertTrue(page.evaluate("api('status')")['candidate_stale'])
        candidate['live_settings_supported'] = True
        path.write_text(json.dumps(candidate))
        self.assertTrue(page.evaluate("api('status')")['candidate_stale'])
        split = page.locator('#config-field-split_screen_60fps')
        bloom = page.locator('#config-field-bloom')
        page.evaluate('refresh()')
        expect(split).to_be_disabled()
        expect(page.locator('#video-runtime-upgrade')).to_be_visible()
        expect(bloom).to_be_disabled()
        expect(page.locator('#bloom-runtime-upgrade')).to_be_visible()
        self.assertTrue(page.evaluate("""async () => { try { await api('settings', {bloom:'0'}); return false; }
            catch (_) { return true; } }"""))
        self.assertTrue(page.evaluate("""async () => { try { await api('settings', {split_screen_60fps:'1'}); return false; }
            catch (_) { return true; } }"""))
        # An older client can post the whole form; don't materialize the unavailable preference.
        page.evaluate("""async () => { const full = (await api('settings')).values;
            full.volume = '1.25'; await api('settings', full); }""")
        stored = (self.local/'user-no-mii/mk8d.ini').read_text()
        self.assertIn('volume = 1.25', stored)
        self.assertNotIn('split_screen_60fps', stored)
        self.assertNotIn('bloom =', stored)
        candidate['bloom_supported'] = True
        path.write_text(json.dumps(candidate))
        self.assertTrue(page.evaluate("api('status')")['candidate_stale'])
        candidate['split_screen_60fps_supported'] = True
        path.write_text(json.dumps(candidate))
        self.assertTrue(page.evaluate("api('status')")['candidate_stale'])
        hd = page.locator('#config-field-dualsense_hd')
        expect(hd).to_be_disabled()
        self.assertTrue(page.evaluate("""async () => {
            try { await api('settings', {dualsense_hd:'1'}); return false; }
            catch (_) { return true; } }"""))
        candidate['rumble_intensity_supported'] = True
        path.write_text(json.dumps(candidate))
        self.assertTrue(page.evaluate("api('status')")['candidate_stale'])
        candidate['stick_deadzone_supported'] = True  # (#238)
        path.write_text(json.dumps(candidate))
        self.assertTrue(page.evaluate("api('status')")['candidate_stale'])
        candidate['course_music_supported'] = True  # (#236)
        path.write_text(json.dumps(candidate))
        self.assertEqual(page.evaluate("api('status')")['candidate_stale'], os.name == 'nt')
        candidate['dualsense_hd_supported'] = True
        path.write_text(json.dumps(candidate))
        self.assertFalse(page.evaluate("api('status')")['candidate_stale'])
        page.evaluate('refresh()')
        if os.name == 'nt':
            expect(hd).to_be_enabled()
            page.locator('#config-sub-controls').click()
            intensity = page.locator('#config-field-rumble_intensity')
            expect(hd).not_to_be_checked()
            hint = page.locator('#config-field-dualsense_hd-hint')
            expect(hint).to_contain_text('GitHub')
            expect(intensity).to_have_value('25')
            hd.check()
            expect(hint).to_contain_text('Sair do jogo')
            expect(hint).to_contain_text('~1 MB')
            expect(intensity).to_have_value('50')
            expect(intensity).to_have_attribute('aria-valuetext', '50%')
            # A status refresh can preserve an unsaved toggle across game exit.
            page.evaluate("async () => { settingsSyncPending = true; await loadGameSettings(); }")
            expect(hd).to_be_checked()
            expect(intensity).to_have_value('50')
            self.save_settings()
            self.assertEqual(page.evaluate("api('settings')")['values']['rumble_intensity'], '50')
            self.assertNotIn('rumble_intensity =', (self.local/'user-no-mii/mk8d.ini').read_text())
            self.assertFalse((self.local/'renhdrum').exists())
            hd.uncheck()
            expect(hint).not_to_contain_text('Sair do jogo')
            expect(intensity).to_have_value('25')
            intensity.fill('0')
            hd.check()
            expect(intensity).to_have_value('0')
            self.save_settings()
            self.assertEqual(page.evaluate("api('settings')")['values']['rumble_intensity'], '0')
            page.locator('#config-sub-image').click()
        expect(split).to_be_enabled()
        expect(page.locator('#video-runtime-upgrade')).to_be_hidden()
        expect(bloom).to_be_enabled()
        expect(page.locator('#bloom-runtime-upgrade')).to_be_hidden()
        active = dict(candidate, profile='mk8d-smm2-qualified', gameplay_verified=True)
        active.pop('split_screen_60fps_supported')
        active.pop('bloom_supported')
        (self.local/'active.json').write_text(json.dumps(active))
        page.evaluate('refresh()')
        expect(split).to_be_disabled()
        expect(bloom).to_be_disabled()
        for capability in ('native_menu_palettes',):
            old = dict(candidate)
            del old[capability]
            path.write_text(json.dumps(old))
            self.assertTrue(page.evaluate("api('status')")['candidate_stale'])
        # Check the Steam guest capability without the qualified installation written above.
        (self.local/'active.json').unlink()
        del candidate['direct_lan_guest_supported']
        path.write_text(json.dumps(candidate))
        state = page.evaluate("api('status')")
        self.assertTrue(state['candidate_stale'])
        self.assertFalse(state['session']['direct_lan_guest_supported'])
        current = {**candidate, 'direct_lan_guest_supported':True}
        path.write_text(json.dumps(current))
        self.assertTrue(page.evaluate("api('status')")['session']['direct_lan_guest_supported'])
        active = {**candidate, 'profile':'mk8d-smm2-qualified', 'gameplay_verified':True}
        active_path = self.local/'active.json'
        active_path.write_text(json.dumps(active))
        self.assertFalse(page.evaluate("api('status')")['session']['direct_lan_guest_supported'])
        page.evaluate("api('mii/create', {name:'Test',color:1,gender:0})")
        error = "async () => { try { await api('steam/join',{lobby:'123',players:2}) } catch(e) { return i18n.t(e.message) } }"
        hint = page.locator('#steam-direct-upgrade')
        for lang,build in [('pt-BR','instalação qualificada'), ('en','qualified installation'), ('es','instalación validada')]:
            page.locator('#language').select_option(lang)
            expect(page.locator('html')).to_have_attribute('lang',lang)
            page.evaluate('refresh()')
            self.assertFalse(hint.evaluate('e => e.hidden'))
            expect(hint).to_contain_text(build)
            self.assertIn(build,page.evaluate(error))
        # A supported qualified installation still wins over a stale candidate.
        active_path.write_text(json.dumps({**active, 'direct_lan_guest_supported':True}))
        path.write_text(json.dumps(candidate))
        page.evaluate('refresh()')
        self.assertTrue(hint.evaluate('e => e.hidden'))
        self.assertTrue(page.evaluate("api('status')")['session']['direct_lan_guest_supported'])
        page.evaluate("api('steam/navigation',{automatic:false})")
        self.assertIn('Activa la navegación automática',page.evaluate(error))
        active_path.unlink()
        page.evaluate('refresh()')
        expect(hint).to_contain_text('Actualiza el juego preparado')
        self.assertIn('actualiza el juego preparado',page.evaluate(error))

    def test_split_screen_rate_uses_the_shared_ini(self):
        page = self.page
        split = page.locator('#config-field-split_screen_60fps')
        expect(split).not_to_be_checked()
        self.assertEqual(page.locator('#settings-groups [data-key]').evaluate_all(
            'els => els.slice(0,6).map(e => e.dataset.key)'), ['theme','aspect','camera_distance','split_screen_60fps','bloom','fullscreen'])
        for language, label in (
            ('en', '60 FPS in 3–8 player split-screen'),
            ('es', '60 FPS en pantalla dividida con 3 a 8 jugadores'),
            ('pt-BR', '60 FPS em tela dividida com 3 a 8 jogadores'),
        ):
            page.locator('#language').select_option(language)
            expect(page.get_by_role('checkbox', name=label)).to_be_visible()
            if language == 'en':
                expect(split).to_have_accessible_description(
                    'Overrides the 30 fps cap when playing with 3-8 players. Strong GPU recommended.')
        split.check()
        with page.expect_response(lambda r: r.url.endswith('/api/settings') and r.request.method=='POST') as response:
            page.locator('#settings-save').click()
        self.assertTrue(response.value.json()['ok'])
        page.reload()
        expect(split).to_be_checked()
        ini = self.local/'user-no-mii/mk8d.ini'
        saved = ini.read_text()
        self.assertIn('split_screen_60fps = 1', saved)
        self.assertIn('future_setting = preserve', saved)
        ini.write_text(saved.replace('split_screen_60fps = 1','split_screen_60fps = 0'))
        expect(split).not_to_be_checked()

    def test_frame_skipping_defaults_off_and_survives_reload(self):
        page = self.page
        page.locator('#language').select_option('en')
        skip = page.get_by_role('checkbox', name='Frame skipping')
        expect(skip).not_to_be_checked()
        skip.check()
        with page.expect_response(lambda r: r.url.endswith('/api/settings') and r.request.method == 'POST') as response:
            page.locator('#settings-save').click()
        self.assertTrue(response.value.json()['ok'])
        page.reload()
        expect(skip).to_be_checked()
        self.assertIn('frame_skipping = 1', (self.local/'user-no-mii/mk8d.ini').read_text())

    def test_anisotropic_filtering_defaults_to_the_game_and_survives_reload(self):  # (#311)
        page = self.page
        page.locator('#language').select_option('en')
        level = page.locator('#config-field-anisotropy')
        expect(level).to_have_value('0')
        expect(level.locator('option')).to_have_text(['Game default', '2x', '4x', '8x', '16x'])
        level.select_option('8')
        with page.expect_response(lambda r: r.url.endswith('/api/settings') and r.request.method == 'POST') as response:
            page.locator('#settings-save').click()
        self.assertTrue(response.value.json()['ok'])
        page.reload()
        expect(page.locator('#config-field-anisotropy')).to_have_value('8')
        ini = self.local/'user-no-mii/mk8d.ini'
        self.assertIn('anisotropy = 8', ini.read_text())
        # a level the runtime would not read shows as the game default
        ini.write_text(ini.read_text().replace('anisotropy = 8', 'anisotropy = 3'))
        page.reload()
        expect(page.locator('#config-field-anisotropy')).to_have_value('0')

    def test_bloom_reads_and_writes_the_shared_ini(self):
        page = self.page
        bloom = page.locator('#config-field-bloom')
        expect(bloom).to_be_checked()
        self.assertEqual(page.locator('#settings-groups [data-key]').evaluate_all(
            'els => els.slice(0,6).map(e => e.dataset.key)'), ['theme','aspect','camera_distance','split_screen_60fps','bloom','fullscreen'])
        for language, description in [('en','glow'), ('es','halo'), ('pt-BR','halo')]:
            page.locator('#language').select_option(language)
            page.get_by_role('checkbox', name='Bloom').focus()
            expect(page.locator('#config-theme-screenshot')).to_have_attribute('src','/settings-previews/bloom-on.webp')
        bloom.uncheck()
        expect(page.locator('#config-theme-screenshot')).to_have_attribute('src','/settings-previews/bloom-off.webp')
        for mode in ('on', 'off'):
            size = page.evaluate("""async mode => {
                const image = new Image();
                image.src = '/settings-previews/bloom-' + mode + '.webp';
                await image.decode();
                return image.width / image.height;
            }""", mode)
            self.assertEqual(size, 16 / 9)
        with page.expect_response(lambda r: r.url.endswith('/api/settings') and r.request.method=='POST') as response:
            page.locator('#settings-save').click()
        self.assertTrue(response.value.json()['ok'])
        page.reload()
        expect(bloom).not_to_be_checked()
        ini = self.local/'user-no-mii/mk8d.ini'
        saved = ini.read_text()
        self.assertIn('bloom = 0', saved)
        self.assertIn('future_setting = preserve', saved)
        ini.write_text(saved.replace('bloom = 0','bloom = 1'))
        expect(bloom).to_be_checked()

    def test_home_opens_settings_defaults_on_and_persists(self):
        page = self.page
        page.locator('#config-sub-controls').click()
        home = page.locator('#config-field-home_opens_menu')
        for language, label in [('pt-BR', 'Botão Home abre as configurações'),
                                ('es', 'El botón Home abre los ajustes'), ('en', 'Home opens settings')]:
            page.locator('#language').select_option(language)
            expect(page.get_by_role('checkbox', name=label)).to_be_checked()
        home.uncheck()
        with page.expect_response(lambda r: r.url.endswith('/api/settings') and r.request.method=='POST') as response:
            page.locator('#settings-save').click()
        self.assertTrue(response.value.json()['ok'])
        page.reload()
        expect(home).not_to_be_checked()
        self.assertIn('home_opens_menu = 0', (self.local/'user-no-mii/mk8d.ini').read_text())

    def test_fullscreen_auto_hide_cursor_persists(self):
        page = self.page
        cursor = page.locator('#config-field-auto_hide_cursor')
        expect(cursor).to_be_checked()
        for language, label in [('es', 'Ocultar el cursor automáticamente'), ('en', 'Auto-hide cursor')]:
            page.locator('#language').select_option(language)
            expect(page.get_by_role('checkbox', name=label)).to_be_checked()
        cursor.uncheck()
        with page.expect_response(lambda r: r.url.endswith('/api/settings') and r.request.method=='POST') as response:
            page.locator('#settings-save').click()
        self.assertTrue(response.value.json()['ok'])
        page.reload()
        expect(cursor).not_to_be_checked()
        self.assertIn('auto_hide_cursor = 0', (self.local/'user-no-mii/mk8d.ini').read_text())

    def test_visual_settings_previews_drafts_and_real_save(self):
        page = self.page
        page.locator('#config-field-theme').select_option('Neon')
        expect(page.locator('#config-theme-screenshot')).to_have_attribute('src','/menu-themes/neon.webp')
        page.locator('#config-field-fullscreen').check()
        expect(page.locator('#config-preview')).to_be_hidden()
        page.locator('#config-tab-launcher').click()
        expect(page.locator('#settings #font-mode')).to_have_count(0)
        colors = page.locator('#launcher-color')
        expect(colors).to_have_value('classic')
        for color in ('blue', 'light', 'dark'):
            with page.expect_response('**/api/launcher-color'):
                colors.select_option(color)
            expect(colors).to_be_enabled()
            expect(page.locator('html')).to_have_attribute('data-palette', color)
        page.locator('#config-tab-video').click()
        expect(page.locator('#config-field-theme')).to_have_value('Neon')
        self.save_settings()
        page.reload()
        expect(page.locator('html')).to_have_attribute('data-palette', 'dark')
        expect(page.locator('#config-field-theme')).to_have_value('Neon')
        expect(page.locator('#config-field-fullscreen')).to_be_checked()
        self.assertIn('future_setting = preserve', (self.local/'user-no-mii/mk8d.ini').read_text())


    def test_aspect_stretch_labels_preview_and_legacy_ini_values(self):
        page = self.page
        aspect = page.locator('#config-field-aspect')
        screenshot = page.locator('#config-theme-screenshot')
        for value, name in [('original','original'), ('unlocked','stretch'), ('ultrawide','ultrawide')]:
            aspect.select_option(value)
            expect(screenshot).to_have_attribute('src', f'/settings-previews/aspect-{name}.webp')
            ratio = screenshot.evaluate('async img => {await img.decode(); return img.naturalWidth / img.naturalHeight}')
            self.assertAlmostEqual(ratio, 21/9, delta=.01)
        for language, label in [('en','Stretch'), ('es','Estirar'), ('pt-BR','Esticar')]:
            page.locator('#language').select_option(language)
            expect(aspect.locator('option[value="unlocked"]')).to_have_text(label)
        aspect.select_option('unlocked')
        self.save_settings()
        page.reload()
        expect(aspect).to_have_value('unlocked')
        self.assertIn('aspect = unlocked', (self.local/'user-no-mii/mk8d.ini').read_text())


    def test_camera_distance_arrows_custom_percentage_and_reload(self):
        page = self.page
        page.locator('#language').select_option('en')
        distance = page.get_by_role('spinbutton', name='Driving camera distance')
        decrease = page.get_by_role('button', name='Decrease camera distance')
        increase = page.get_by_role('button', name='Increase camera distance')
        distance.focus()
        expect(page.locator('#config-preview')).to_be_hidden()
        expect(distance).to_have_value('100')
        increase.click()
        expect(distance).to_have_value('110')
        distance.fill('117')
        distance.press('ArrowDown')
        expect(distance).to_have_value('107')
        decrease.click()
        expect(distance).to_have_value('97')
        distance.fill('78')
        decrease.click()
        expect(distance).to_have_value('75')
        distance.fill('148')
        distance.press('ArrowUp')
        expect(distance).to_have_value('150')
        for invalid in ('74', '151', '117.5'):
            distance.fill(invalid)
            self.assertFalse(distance.evaluate('(input) => input.checkValidity()'))
        distance.fill('117')
        page.locator('#settings-save').click()
        expect(page.locator('#settings-save')).to_be_disabled()
        page.reload()
        expect(distance).to_have_value('117')
        ini = (self.local/'user-no-mii/mk8d.ini').read_text()
        self.assertIn('camera_distance = 117', ini)
        self.assertIn('future_setting = preserve', ini)
        for language, name, arrow, rebuild in (
            ('es', 'Distancia de la cámara de conducción', 'Aumentar la distancia de la cámara', 'compilarlo por completo'),
            ('pt-BR', 'Distância da câmera de pilotagem', 'Aumentar distância da câmera', 'compilação completa'),
        ):
            page.locator('#language').select_option(language)
            expect(page.get_by_role('spinbutton', name=name)).to_have_value('117')
            page.get_by_role('spinbutton', name=name).focus()
            expect(page.locator('#config-preview')).to_be_hidden()
            expect(page.get_by_role('button', name=arrow)).to_be_visible()

    def test_ultrawide_round_trip_preview_and_frame_generation_fallback(self):
        page = self.page
        aspect = page.locator('#config-field-aspect')
        expect(aspect).to_have_value('original')
        aspect.select_option('ultrawide')
        expect(page.locator('#config-theme-screenshot')).to_have_attribute('src','/settings-previews/aspect-ultrawide.webp')
        frame_gen = page.locator('#config-field-frame_gen')
        frame_gen.select_option('120')
        expect(aspect).to_have_value('ultrawide')
        expect(page.locator('#config-preview')).to_be_hidden()
        self.save_settings()
        page.reload()
        expect(aspect).to_have_value('ultrawide')
        expect(frame_gen).to_have_value('120')
        self.assertIn('frame_gen = 120', (self.local/'user-no-mii/mk8d.ini').read_text())


    def test_stick_deadzone_saves_and_reloads(self):
        page = self.page
        page.locator('#config-sub-controls').click()
        deadzone = page.locator('#config-field-stick_deadzone')
        expect(deadzone).to_be_visible()
        expect(deadzone).to_have_value('10')
        expect(deadzone).to_have_attribute('max', '50')
        page.locator('#language').select_option('es')
        expect(page.get_by_role('spinbutton', name='Zona muerta de los sticks (%)')).to_have_value('10')
        deadzone.fill('17')
        with page.expect_response(lambda r: r.url.endswith('/api/settings') and r.request.method=='POST') as response:
            page.locator('#settings-save').click()
        self.assertTrue(response.value.json()['ok'])
        page.reload()
        page.locator('#config-sub-controls').click()
        expect(deadzone).to_have_value('17')
        self.assertIn('stick_deadzone = 17', (self.local/'user-no-mii/mk8d.ini').read_text())

    def test_rumble_intensity_can_be_reduced_and_muted(self):
        page = self.page
        page.locator('#config-sub-controls').click()
        intensity = page.locator('#config-field-rumble_intensity')
        expect(intensity).to_have_value('25')
        for value in ('35', '0', '100'):
            intensity.fill(value)
            self.save_settings()
            page.reload()
            page.locator('#config-sub-controls').click()
            expect(intensity).to_have_value(value)
            self.assertIn('rumble_intensity = '+value, (self.local/'user-no-mii/mk8d.ini').read_text())

    def test_audio_controller_mappings_and_keyboard_modules(self):
        page = self.page
        page.locator('#config-sub-audio').click()
        page.locator('#config-field-volume').fill('65')
        expect(page.locator('#config-field-volume')).to_have_value('65')
        expect(page.locator('#config-preview')).to_be_hidden()
        page.locator('#config-sub-controls').click()
        icons = page.locator('#config-field-prompts')
        controller = page.locator('#config-controller-preview')
        for style, bumper, touchpad in (
            ('nintendo', 'L', False),
            ('xbox', 'LB', False),
            ('playstation', 'L1', True),
        ):
            icons.select_option(style)
            expect(controller.locator('[data-pad-shoulder="left"]')).to_have_text(bumper)
            expect(controller.locator('.config-pad-touchpad')).to_be_visible(visible=touchpad)
        page.get_by_text('Mapeamento do controle', exact=True).click()
        page.evaluate("""() => {
            window.qaButtons = Array.from({length:17}, () => ({pressed:false}));
            navigator.getGamepads = () => [{index:0,mapping:'standard',buttons:window.qaButtons}];
        }""")
        pad = page.locator('#config-field-bind_pad_a-binding')
        pad.click()
        expect(page.locator('#binding-dialog #config-controller-preview')).to_be_visible()
        page.keyboard.press('KeyJ')
        expect(page.locator('#binding-dialog')).to_be_visible()
        page.evaluate('qaButtons[0].pressed = true')
        expect(page.locator('#config-field-bind_pad_a')).to_have_value('south')
        expect(page.locator('#config-field-bind_pad_b')).to_have_value('east')
        expect(page.locator('#binding-dialog')).to_be_hidden()
        page.get_by_text('Mapeamento do teclado', exact=True).click()
        page.locator('#config-field-bind_key_a-binding').click()
        expect(page.locator('#binding-dialog #config-controller-preview')).to_have_count(0)
        page.evaluate('qaButtons[1].pressed = true')
        expect(page.locator('#binding-dialog')).to_be_visible()
        page.keyboard.press('Space')
        expect(page.locator('#config-field-bind_key_a')).to_have_value('Space')
        page.locator('#config-tab-video').focus()
        page.keyboard.press('ArrowRight')
        expect(page.locator('#config-tab-launcher')).to_be_focused()
        expect(page.locator('#config-panel-launcher')).to_be_visible()
        page.locator('#config-tab-video').click()
        page.locator('#config-sub-audio').click()
        expect(page.locator('#config-field-volume')).to_have_value('65')
        self.save_settings()


    def test_quick_game_language_save_preserves_drafts_and_handles_failure(self):
        page = self.page
        launcher_language = page.locator('#language').input_value()
        expect(page.locator('#play-game-language')).to_be_hidden()
        expect(page.locator('#config-field-language')).to_be_hidden()
        page.locator('#config-field-theme').select_option('Neon')
        page.locator('[data-tab="play"]').click()
        page.locator('#play-language').click()
        patches = []
        page.on('request', lambda request: patches.append(request.post_data_json)
                if request.url.endswith('/api/settings') and request.method == 'POST' else None)
        page.locator('#play-game-language').select_option('fr')
        expect(page.locator('#play-game-language-status')).to_contain_text('Salvo')
        self.assertEqual(patches, [{'language': 'fr'}])
        ini = (self.local/'user-no-mii/mk8d.ini').read_text()
        self.assertIn('language = fr', ini)
        self.assertIn('theme = Native', ini)
        expect(page.locator('#language')).to_have_value(launcher_language)
        self.shot('08-play-language')
        page.locator('[data-tab="settings"]').click()
        expect(page.locator('#config-field-language')).to_have_value('fr')
        expect(page.locator('#config-field-theme')).to_have_value('Neon')
        expect(page.locator('#settings-save')).to_be_enabled()
        self.save_settings()
        self.assertEqual(patches[-1], {'theme': 'Neon'})
        page.reload()
        page.locator('[data-tab="play"]').click()
        page.locator('#play-language').click()
        expect(page.locator('#play-game-language')).to_have_value('fr')
        page.route('**/api/settings', lambda route: route.fulfill(json={'ok':False,'error':'Falha de teste'})
                   if route.request.method == 'POST' else route.continue_())
        page.locator('#play-game-language').select_option('en-US')
        expect(page.locator('#play-game-language-status')).to_contain_text('Não foi possível salvar')
        expect(page.locator('#play-game-language')).to_have_value('fr')
        page.unroute('**/api/settings')
        page.locator('#play-game-language').select_option('en-US')
        expect(page.locator('#play-game-language-status')).to_contain_text('Salvo')
        page.set_viewport_size({'width':390,'height':844})
        self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
        self.shot('09-settings-language-mobile')
        expect(page.locator('#play-game-language')).to_have_value('en-US')
        self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
        self.shot('10-play-language-mobile')
        waiting = []
        page.route('**/api/settings', lambda route: waiting.append(route)
                   if route.request.method == 'POST' else route.continue_())
        page.locator('#play-game-language').select_option('es')
        expect(page.locator('#play-game-language-status')).to_contain_text('Salvando')
        expect(page.locator('#play-game-language')).to_be_disabled()
        self.assertEqual(len(waiting), 1)
        page.locator('#play-main').dispatch_event('click')
        expect(page.locator('#notice')).to_contain_text('Aguarde o idioma')
        waiting[0].continue_()
        expect(page.locator('#play-game-language-status')).to_contain_text('Salvo')
        page.unroute('**/api/settings')
        token = page.locator('meta[name="mk8-token"]').get_attribute('content')
        state = page.request.get(self.url+'/api/status',headers={'X-MK8-Token':token}).json()['data']
        state['game_pid'] = 123
        page.route('**/api/status',lambda route:route.fulfill(json={'ok':True,'data':state}))
        page.evaluate('refresh()')
        expect(page.locator('#play-game-language')).to_be_disabled()

    def test_discord_presence_opt_in(self):
        page = self.page
        toggle = page.locator('#launcher-discord')
        page.locator('#config-tab-launcher').click()
        expect(toggle).to_be_enabled()
        expect(toggle).not_to_be_checked()
        for enabled in (True, False):
            with page.expect_response('**/api/discord-presence') as response:
                toggle.set_checked(enabled)
            self.assertTrue(response.value.ok)
            page.reload()
            page.locator('#config-tab-launcher').click()
            expect(toggle).to_be_enabled()
            expect(toggle).to_be_checked(checked=enabled)

    def test_discord_presence_unavailable_without_id(self):
        self.page.locator('#config-tab-launcher').click()
        expect(self.page.locator('#discord-hint')).to_have_text('Indisponível nesta versão.')
        expect(self.page.locator('#launcher-discord')).to_be_disabled()

    def test_rounded_corners_persist_without_rounding_tab_joins(self):
        page = self.page
        install = page.locator('[data-tab="install"]')
        play = page.locator('[data-tab="play"]')
        settings = page.locator('[data-tab="settings"]')
        # Rounded corners are the default.
        expect(page.locator('html')).to_have_attribute('data-corners', 'rounded')
        install.click()
        expect(page.locator('#install .flow-steps > button')).to_have_count(2)
        expect(page.locator('#install #build-state')).to_have_count(0)
        expect(page.locator('#step-files')).to_have_css('overflow', 'visible')
        expect(page.locator('.game-source-option').first).to_have_css('border-radius', '9px')
        settings.click()
        page.locator('#config-tab-launcher').click()
        toggle = page.locator('#launcher-corners')
        expect(toggle).to_be_checked()
        with page.expect_response('**/api/launcher-corners'):
            toggle.uncheck()
        expect(page.locator('html')).to_have_attribute('data-corners', 'square')
        page.reload()
        expect(page.locator('html')).to_have_attribute('data-corners', 'square')
        install.click()
        expect(page.locator('.game-source-option').first).to_have_css('border-radius', '0px')
        expect(page.locator('#tile-base .ft-icon')).to_have_css('border-radius', '0px')
        settings.click()
        page.locator('#config-tab-launcher').click()
        expect(toggle).not_to_be_checked()
        with page.expect_response('**/api/launcher-corners'):
            toggle.check()
        page.reload()
        expect(page.locator('html')).to_have_attribute('data-corners', 'rounded')
        play.click()
        page.locator('#play-content').click()
        buttons = page.locator('[data-play-addon]')
        expect(buttons.first).to_have_css('border-radius', '9px 0px 0px 9px')
        expect(buttons.nth(1)).to_have_css('border-radius', '0px')
        expect(buttons.last).to_have_css('border-radius', '0px 9px 9px 0px')
        for width in (1280, 390):
            page.set_viewport_size({'width':width, 'height':840})
            self.assertAlmostEqual(buttons.nth(1).evaluate(
                "el => parseFloat(getComputedStyle(el, '::before').height) / el.clientHeight"), .5, delta=.015)
            expect(buttons.nth(1)).to_have_css('border-inline-start-width', '0px')

    def test_content_switches_and_mobile(self):
        page = self.page
        page.set_viewport_size({'width':390,'height':844})
        page.emulate_media(reduced_motion='reduce')
        page.locator('[data-tab="play"]').click()
        page.locator('#play-content').click()
        for tab in ('dlc', 'ctgp', 'fonts', 'mods'):
            page.locator(f'[data-play-addon="{tab}"]').click()
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'), tab)
        expect(page.locator('#play-content-panel .flow-addon-tabs')).to_have_css('border-bottom-width', '0px')
        page.locator('[data-tab="settings"]').click()
        for module in ('video', 'launcher'):
            page.locator(f'#config-tab-{module}').click()
            expect(page.locator(f'#config-panel-{module}')).to_be_visible()
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'), module)



if __name__ == '__main__':
    unittest.main()
