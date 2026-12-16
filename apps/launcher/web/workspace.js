/* The launcher edits the game's existing settings schema. */
(() => {
  const get = id => document.getElementById(id);
  const panel = get('settings'), form = get('game-settings'), fields = get('settings-fields');
  const actions = get('settings-actions'), controller = get('config-controller-preview');
  panel.classList.add('config-modular');
  panel.querySelector('.panel-head > div').append(get('settings-hint'));
  const nav = document.createElement('nav');
  nav.className = 'config-modules';
  nav.setAttribute('role', 'tablist');
  nav.setAttribute('aria-label', i18n.t('Módulos de configuração'));
  i18n.html(nav, '<button type="button" id="config-tab-video" role="tab" data-config-module="video" aria-controls="config-panel-video">Configurações do jogo</button><button type="button" id="config-tab-launcher" role="tab" data-config-module="launcher" aria-controls="config-panel-launcher">Configurações do launcher</button>');
  form.before(nav);
  const game = document.createElement('section');
  game.id = 'config-panel-video';
  game.className = 'config-module-panel';
  form.before(game); game.append(form);
  const launcher = document.createElement('section');
  launcher.id = 'config-panel-launcher';
  launcher.className = 'config-module-panel';
  i18n.html(launcher, '<label class="launcher-color-row" for="launcher-color">Esquema de cores<select id="launcher-color"><option value="classic">Clássico</option><option value="blue">Azul</option><option value="light">Claro</option><option value="dark">Escuro</option></select></label><label class="launcher-color-row" for="launcher-corners">Cantos arredondados<input id="launcher-corners" type="checkbox" role="switch"></label>');
  game.after(launcher);
  const presenceRow = document.createElement('div');
  i18n.html(presenceRow, '<label class="launcher-color-row" for="launcher-discord">Discord Rich Presence<input id="launcher-discord" type="checkbox" role="switch" aria-describedby="discord-hint" disabled></label><p class="hint" id="discord-hint"></p>');
  launcher.append(presenceRow);
  const presence = get('launcher-discord');
  api('discord-presence').then(({ enabled, available }) => {
    presence.checked = enabled;
    presence.disabled = !available && !enabled;
    i18n.text(get('discord-hint'), available
      ? 'Mostra o jogo e o tempo de partida no Discord a partir da próxima partida.'
      : 'Indisponível nesta versão.');
    presence.onchange = async () => {
      presence.disabled = true;
      try { await api('discord-presence', { enabled: presence.checked }); }
      catch (error) { presence.checked = !presence.checked; notice(error.message, true); }
      finally { presence.disabled = !available && !presence.checked; }
    };
  }).catch(error => notice(error.message, true));

  const resetMods = document.createElement('button');
  resetMods.type = 'button';
  resetMods.id = 'nextendo-mods-reset';
  resetMods.className = 'ghost';
  resetMods.hidden = true;
  resetMods.disabled = true;
  i18n.text(resetMods, 'Restaurar pergunta sobre mods no Nextendo');
  resetMods.onclick = () => action(() => api('nextendo/mods/reset', {}));
  launcher.append(resetMods);
  for (const section of [game, launcher]) {
    section.setAttribute('role', 'tabpanel');
    section.setAttribute('aria-labelledby', section.id.replace('panel', 'tab'));
  }
  const palette = get('launcher-color');
  const page = document.documentElement;
  palette.value = page.dataset.palette || 'classic';
  palette.onchange = async () => {
    const color = palette.value, previous = page.dataset.palette;
    page.dataset.palette = color;
    palette.disabled = true;
    try { await api('launcher-color', { color }); }
    catch (error) { page.dataset.palette = palette.value = previous; notice(error.message, true); }
    finally { palette.disabled = false; }
  };

  const corners = get('launcher-corners');
  corners.checked = page.dataset.corners !== 'square';
  corners.onchange = async () => {
    const previous = page.dataset.corners;
    page.dataset.corners = corners.checked ? 'rounded' : 'square';
    corners.disabled = true;
    try { await api('launcher-corners', { rounded: corners.checked }); }
    catch (error) {
      page.dataset.corners = previous;
      corners.checked = previous === 'rounded';
      notice(error.message, true);
    } finally { corners.disabled = false; }
  };

  const subnav = document.createElement('nav');
  subnav.className = 'config-subnav';
  subnav.setAttribute('role', 'tablist');
  subnav.setAttribute('aria-label', i18n.t('Vídeo, áudio, controles e experimental'));
  i18n.html(subnav, '<button type="button" role="tab" id="config-sub-image" data-config-sub="image" aria-controls="settings-fields">Imagem</button><button type="button" role="tab" id="config-sub-audio" data-config-sub="audio" aria-controls="settings-fields">Áudio</button><button type="button" role="tab" id="config-sub-controls" data-config-sub="controls" aria-controls="settings-fields">Controles</button><button type="button" role="tab" id="config-sub-experimental" data-config-sub="experimental" aria-controls="settings-fields">Experimental</button>');
  const workspace = document.createElement('div');
  workspace.className = 'config-workspace';
  fields.setAttribute('role', 'tabpanel');
  const preview = document.createElement('aside');
  preview.id = 'config-preview'; preview.className = 'config-preview';
  i18n.html(preview, '<header><span id="config-preview-kind" class="config-preview-label">Captura do jogo</span><h2 id="config-preview-title"></h2><p id="config-preview-value"></p></header><img id="config-theme-screenshot" alt="">');
  workspace.append(fields, preview); form.prepend(subnav, workspace);

  let module = 'video', sub = 'image', focusKey = 'theme';
  const byKey = key => fields.querySelector('[data-key="' + key + '"]');
  const images = {
    theme: { Native: 'native', Neon: 'neon', Glacier: 'glacier', Ember: 'ember' },
    aspect: { original: 'aspect-original', unlocked: 'aspect-stretch', ultrawide: 'aspect-ultrawide' },
    bloom: { true: 'bloom-on', false: 'bloom-off' },
  };
  function updatePreview() {
    const input = byKey(focusKey);
    const image = images[focusKey]?.[input?.type === 'checkbox' ? input.checked : input?.value];
    preview.hidden = module !== 'video' || sub !== 'image' || !image;
    if (preview.hidden) return;
    const title = input.labels[0].querySelector('.config-option-name').textContent;
    const value = input.type === 'checkbox' ? i18n.t(input.checked ? 'Ativado' : 'Desativado') : input.selectedOptions[0].textContent;
    get('config-preview-title').textContent = title;
    get('config-preview-value').textContent = value;
    const screenshot = get('config-theme-screenshot');
    screenshot.alt = focusKey === 'theme'
      ? i18n.t('Menu de vídeo no tema ' + value + '.')
      : title + ' · ' + value;
    screenshot.src = (focusKey === 'theme' ? '/menu-themes/' : '/settings-previews/') + image + '.webp';
  }
  const hints = {
    theme: 'Aparência do menu F1, dentro do jogo.',
    aspect: 'Ultrawide amplia a imagem em corridas e batalhas compatíveis com um jogador local.',
    fullscreen: 'Também pode alternar com F11 ou Alt+Enter.',
    camera_distance: 'De 75% a 150% em corridas e batalhas compatíveis com um jogador local. 100% é a distância original.',
    split_screen_60fps: 'Substitui o limite de 30 FPS ao jogar com 3 a 8 jogadores. Recomenda-se uma GPU potente.',
    eight_players: 'Ativa a tela dividida local experimental para 5 a 8 jogadores na próxima abertura do jogo.',
    parallel_record: 'Grava os comandos Vulkan em threads auxiliares e cria os descriptor sets nelas. Já ativo com 5 a 8 jogadores. Desligado com DLSS ou FSR.',
    prefetch_thread: 'Prepara shaders e pipelines em uma thread própria enquanto o quadro é traduzido. Já ativo com 5 a 8 jogadores.',
    chunk_submit: 'Envia o quadro à GPU a cada 300 desenhos, para ela começar antes. Já ativo com 5 a 8 jogadores.',
    occlusion_visible: 'Objetos opacos cuja oclusão ainda não foi medida são desenhados em vez de esperar a GPU. Já ativo com 5 a 8 jogadores.',
    occlusion_known: 'Decide sem esperar a GPU quando o resultado da oclusão já é conhecido. Já ativo com 5 a 8 jogadores.',
    bloom: 'Cria um halo ao redor de objetos brilhantes.',
    auto_hide_cursor: 'Oculta o cursor parado em tela cheia.',
    home_opens_menu: 'Desligado: o Home fica com o sistema (Steam); Select+Start, F1 e a chave inglesa continuam abrindo as configurações.',
    frame_skipping: 'Reduz a frequência de atualização das vistas quando a renderização da corrida atrasa.',
    show_fps: 'Mostra as taxas de quadros do jogo e da imagem exibida.',
    show_memory: 'Mostra quanto de memória o jogo está usando.',
    resolution: 'Equilíbrio entre detalhe e custo de renderização.',
    upscaler: 'FSR 3, FSR 4 e DLSS são experimentais.',
    antialias: 'Suaviza contornos serrilhados na imagem.',
    anisotropy: 'Deixa nítidas as texturas vistas de lado, como a pista à frente. Vale na próxima abertura do jogo.',
    frame_gen: 'Adiciona quadros à imagem sem acelerar a simulação do jogo.',
    skip_intro: 'Pula os logotipos na próxima abertura.',
    ahead_fast: 'Usa todos os núcleos da CPU para preparar shaders na próxima abertura.',
    volume: 'Ajusta o volume geral do jogo.',
    reverb: 'Mantém o efeito de eco do ambiente do jogo.',
    movie_audio: 'Reproduz o áudio dos vídeos do jogo.',
    mute_in_background: 'Silencia o jogo quando outra janela está em foco.',
    course_music: 'Desligue para correr só com os efeitos.',
    dualsense_hd: 'Ao ativar, o launcher baixa o RenHDrum do GitHub (~1 MB) na próxima abertura do jogo.',
    rumble_intensity: '0% desliga a vibração. O padrão é 50% para o DualSense HD via USB e 25% para os demais controles.',
    language: 'Muda o idioma na próxima abertura do jogo.',
    prompts: 'Símbolos Nintendo, Xbox ou PlayStation.',
    stick_deadzone: 'Ignora movimentos pequenos perto do centro dos analógicos.',
  };
  function enhanceFields() {
    for (const group of get('settings-groups').querySelectorAll('.settings-group')) {
      const first = group.querySelector('[data-key]')?.dataset.key;
      group.dataset.configSection = first === 'theme' ? 'image' : first === 'volume' ? 'audio' : first === 'eight_players' ? 'experimental' : 'controls';
      group.querySelector('h2')?.setAttribute('hidden', '');
      if (group.tagName === 'DETAILS' && !group.querySelector('.binding-help')) {
        const keyboard = first.startsWith('bind_key_');
        const hint = document.createElement('p');
        hint.id = keyboard ? 'keyboard-binding-help' : 'controller-binding-help';
        hint.className = 'hint binding-help';
        i18n.text(hint, keyboard ? 'Escolha uma ação e pressione a nova tecla.'
          : 'Escolha uma ação e pressione o novo botão do controle.');
        group.querySelector('summary').after(hint);
      }
      for (const input of group.querySelectorAll('[data-key]')) {
        if (input.dataset.configDecorated) continue;
        input.dataset.configDecorated = '1'; input.id = 'config-field-' + input.dataset.key;
        const label = input.labels[0];
        label.htmlFor = input.id;
        input.closest('.settings-grid > *').classList.add('config-option');
        if (input.dataset.key === 'language') label.hidden = true;
        const caption = label.querySelector('span');
        caption.classList.add('config-option-name');
        caption.id = input.id + '-label';
        input.setAttribute('aria-labelledby', caption.id);
        const copy = document.createElement('span');
        copy.className = 'config-option-copy'; copy.append(caption);
        for (const hint of [...label.children].filter(child => child.tagName === 'SMALL')) copy.append(hint);
        if (hints[input.dataset.key]) {
          const hint = document.createElement('small');
          i18n.text(hint, hints[input.dataset.key]);
          hint.id = input.id + '-hint'; copy.append(hint); input.setAttribute('aria-describedby', hint.id);
        }
        label.prepend(copy);
        if (input.type === 'checkbox') {
          label.classList.add('config-toggle-row');
          input.classList.add('settings-switch');
          const wrapper = document.createElement('span');
          wrapper.className = 'config-switch'; wrapper.append(input);
          label.append(wrapper);
        }
        if (['keyboard', 'controller'].includes(input.dataset.choices)) {
          addBinding(input, caption, group.querySelector('.binding-help').id);
        }
        if (input.dataset.key === 'prompts') {
          label.after(controller);
          controller.hidden = false;
        }
      }
    }
    applySections(); syncFields();
  }

  const dialog = document.createElement('dialog');
  dialog.id = 'binding-dialog';
  dialog.setAttribute('aria-labelledby', 'binding-title');
  i18n.html(dialog, '<h2 id="binding-title"></h2><p id="binding-prompt" role="status"></p><div class="row"><button type="button" id="binding-clear">Limpar tecla</button><button type="button" id="binding-cancel" autofocus>Cancelar</button></div>');
  panel.append(dialog);
  let binding, frame;
  const buttons = ['south','east','west','north','lshoulder','rshoulder','ltrigger','rtrigger','back','start','lstick','rstick','dpad_up','dpad_down','dpad_left','dpad_right','guide'];
  const keyCodes = {
    ArrowUp:'Up', ArrowDown:'Down', ArrowLeft:'Left', ArrowRight:'Right', Enter:'Return', Space:'Space',
    AltLeft:'Left Alt', AltRight:'Right Alt', ShiftLeft:'Left Shift', ShiftRight:'Right Shift',
    ControlLeft:'Left Ctrl', ControlRight:'Right Ctrl', MetaLeft:'Left GUI', MetaRight:'Right GUI',
    NumpadEnter:'Keypad Enter', NumpadAdd:'Keypad +', NumpadSubtract:'Keypad -',
    NumpadMultiply:'Keypad *', NumpadDivide:'Keypad /', NumpadDecimal:'Keypad .',
    Minus:'-', Equal:'=', BracketLeft:'[', BracketRight:']', Backslash:'\\', IntlBackslash:'\\',
    Semicolon:';', Quote:"'", Backquote:'\x60', Comma:',', Period:'.', Slash:'/',
  };
  function syncControllerPreview() {
    const layout = byKey('prompts')?.value;
    const playStation = layout === 'playstation', nintendo = layout === 'nintendo';
    const labels = playStation ? ['△', '○', '×', '□'] : nintendo ? ['X', 'A', 'B', 'Y'] : ['Y', 'B', 'A', 'X'];
    controller.querySelector('[data-pad-shoulder="left"]').textContent = playStation ? 'L1' : nintendo ? 'L' : 'LB';
    controller.querySelector('[data-pad-shoulder="right"]').textContent = playStation ? 'R1' : nintendo ? 'R' : 'RB';
    for (const node of controller.querySelectorAll('.config-pad-touchpad, .config-pad-sym')) node.toggleAttribute('hidden', !playStation);
    for (const node of controller.querySelectorAll('.config-pad-guide, .config-pad-light, .config-pad-asym')) node.toggleAttribute('hidden', playStation);
    ['north', 'east', 'south', 'west'].forEach((position, index) => {
      controller.querySelector('[data-pad-text="' + position + '"]').textContent = labels[index];
      controller.querySelector('[data-pad="' + position + '"]').classList.toggle('highlight', binding?.value === position);
    });
  }
  function assignBinding(value) {
    if (fields.disabled || !binding || !Array.from(binding.options).some(option => option.value === value)) return false;
    binding.value = value;
    binding.dispatchEvent(new Event('change', { bubbles: true }));
    dialog.close();
    return true;
  }
  function addBinding(input, caption, description) {
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'binding-button';
    button.id = input.id + '-binding';
    button.setAttribute('aria-labelledby', caption.id + ' ' + button.id);
    button.setAttribute('aria-describedby', description);
    input.hidden = true;
    input.after(button);
    button.onclick = () => {
      if (fields.disabled) return;
      binding = input;
      get('binding-title').textContent = caption.textContent;
      const keyboard = input.dataset.choices === 'keyboard';
      get('binding-clear').hidden = !keyboard;
      i18n.text(get('binding-prompt'), keyboard ? 'Pressione uma tecla.' : 'Pressione um botão do controle.');
      if (!keyboard) {
        dialog.querySelector('.row').before(controller);
        controller.hidden = false;
        syncControllerPreview();
      }
      dialog.showModal();
      if (keyboard) return;
      const readPads = () => Array.from(navigator.getGamepads?.() ?? []).filter(pad => pad?.mapping === 'standard');
      const last = new Map(readPads().map(pad => [pad.index, pad.buttons.map(button => button.pressed)]));
      const scan = () => {
        for (const pad of readPads()) {
          const current = pad.buttons.map(button => button.pressed);
          const previous = last.get(pad.index);
          last.set(pad.index, current);
          const index = current.findIndex((pressed, n) => pressed && !previous?.[n] && buttons[n]);
          if (index >= 0 && assignBinding(buttons[index])) return;
        }
        frame = requestAnimationFrame(scan);
      };
      scan();
    };
  }
  get('binding-clear').onclick = () => assignBinding('none');
  get('binding-cancel').onclick = () => dialog.close();
  dialog.addEventListener('close', () => {
    cancelAnimationFrame(frame);
    binding = null;
    if (dialog.contains(controller)) {
      byKey('prompts').labels[0].after(controller);
      syncControllerPreview();
    }
  });
  new MutationObserver(() => {
    if (fields.disabled && dialog.open) dialog.close();
  }).observe(fields, { attributes: true, attributeFilter: ['disabled'] });
  dialog.addEventListener('keydown', event => {
    if (!binding || event.repeat || event.key === 'Escape') return;
    if (binding.dataset.choices !== 'keyboard') {
      if (event.key !== 'Tab') event.preventDefault();
      return;
    }
    const code = event.code;
    const value = keyCodes[code] || (/^(Key[A-Z]|Digit[0-9])$/.test(code) ? code.slice(-1)
      : /^Numpad[0-9]$/.test(code) ? 'Keypad ' + code.slice(-1) : event.key);
    if (assignBinding(value)) event.preventDefault();
  });
  function syncFields() {
    const hd = byKey('dualsense_hd');
    const hint = get('config-field-dualsense_hd-hint');
    if (hd && hint) i18n.text(hint, hd.checked
      ? 'Se o jogo estiver aberto, escolha Sair do jogo. Inicie pelo launcher para baixar e verificar o RenHDrum do GitHub (~1 MB) se necessário. Se falhar, a vibração padrão continua ativa.'
      : hints.dualsense_hd);
    for (const button of form.querySelectorAll('.binding-button')) {
      const input = button.previousElementSibling;
      button.textContent = input.selectedOptions[0]?.textContent || input.value;
    }
    syncControllerPreview();
    updatePreview();
  }

  function tabs(container, name, select) {
    const items = [...container.querySelectorAll('button')];
    container.addEventListener('click', event => {
      const button = event.target.closest('button');
      if (button) select(button.dataset[name]);
    });
    container.addEventListener('keydown', event => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      const current = items.indexOf(event.target);
      if (current < 0) return;
      event.preventDefault();
      const next = event.key === 'Home' ? 0 : event.key === 'End' ? items.length - 1
        : (current + (event.key === 'ArrowRight' ? 1 : -1) + items.length) % items.length;
      select(items[next].dataset[name]); items[next].focus({ preventScroll: true });
    });
  }
  function applySections() {
    game.hidden = module !== 'video'; launcher.hidden = module !== 'launcher';
    actions.hidden = panel.hidden || game.hidden;
    get('settings-hint').hidden = game.hidden;
    workspace.classList.toggle('config-image', sub === 'image');
    for (const button of [...nav.children, ...subnav.children]) {
      const active = (button.dataset.configModule === module || button.dataset.configSub === sub);
      button.setAttribute('aria-selected', String(active));
      button.tabIndex = active ? 0 : -1;
    }
    fields.setAttribute('aria-labelledby', 'config-sub-' + sub);
    for (const group of get('settings-groups').querySelectorAll('.settings-group')) {
      group.hidden = group.dataset.configSection !== sub;
    }
    updatePreview();
  }
  tabs(nav, 'configModule', name => { module = name; applySections(); });
  tabs(subnav, 'configSub', name => { sub = name; focusKey = name === 'image' ? 'theme' : ''; applySections(); });
  for (const name of ['focusin', 'input', 'change']) form.addEventListener(name, event => {
    const input = event.target.closest('[data-key]');
    if (input) focusKey = input.dataset.key;
    syncFields();
  });
  window.addEventListener('gamesettingsloaded', enhanceFields);
  window.addEventListener('languagechange', syncFields);
  window.addEventListener('launchertabchange', () => {
    actions.hidden = panel.hidden || game.hidden;
  });
  applySections();
})();


/* Support prepares a user-reviewed GitHub draft; it never publishes an issue. */
(() => {
  const get = id => document.getElementById(id), root = get('support');
  root.classList.add('support-guided');
  const grid = root.querySelector('.grid2'), updates = get('update-check').closest('.card'), report = get('report').closest('.card');
  updates.classList.add('support-updates'); grid.before(updates);
  const updateCopy = document.createElement('div'); updateCopy.className = 'support-update-copy';
  updateCopy.append(updates.querySelector('h2'), get('update-state'), updates.querySelector('.fine')); updates.prepend(updateCopy);
  const check = get('update-check'), originalCheck = check.onclick;
  check.onclick = async () => {
    if (busy) return;
    check.disabled = true; updates.setAttribute('aria-busy', 'true');
    try { await originalCheck(); } finally { check.disabled = false; updates.setAttribute('aria-busy', 'false'); }
  };
  grid.className = 'support-workspace';
  const form = document.createElement('form'); form.id = 'support-bug-form'; form.className = 'card support-bug-form';
  i18n.html(form, `<h2>Conte o que aconteceu</h2><label for="support-bug-title">Título do problema<input id="support-bug-title" maxlength="120" required placeholder="Ex.: controle para de responder ao abrir a sala"></label><div class="support-form-row"><label for="support-bug-area">Onde aconteceu?<select id="support-bug-area"><option>Launcher</option><option>Instalação e build</option><option>Jogo</option><option>Perfil Mii</option><option>Multijogador Steam</option><option>Controle e áudio</option><option>DLC / CTGP</option><option>Atualização</option></select></label><label for="support-bug-frequency">Frequência<select id="support-bug-frequency"><option>Sempre</option><option>Às vezes</option><option>Aconteceu uma vez</option></select></label></div><label for="support-bug-description">O que aconteceu?<textarea id="support-bug-description" rows="4" maxlength="2000" required placeholder="Descreva o erro e o que você estava fazendo."></textarea></label><details class="support-more"><summary>Passos e resultado esperado (opcional)</summary><label for="support-bug-steps">Como reproduzir<textarea id="support-bug-steps" rows="3" maxlength="1500" placeholder="1. Abri o launcher…&#10;2. Cliquei em…"></textarea></label><label for="support-bug-expected">O que deveria acontecer?<textarea id="support-bug-expected" rows="2" maxlength="800"></textarea></label></details><p class="fine">O relato será público se você publicar uma Issue. Revise o texto e os anexos antes de enviar.</p>`);
  grid.prepend(form);
  const aside = document.createElement('div'); aside.className = 'support-share'; grid.append(aside); aside.append(report);
  i18n.text(report.querySelector('h2'), 'Logs para o diagnóstico');
  i18n.text(report.querySelector('p.muted'), 'Gera um ZIP local com logs e configurações. Saves, arquivos do jogo e arquivos de chaves ficam de fora. O nome da conta e a pasta do perfil são ocultados quando disponíveis.');
  const download = document.createElement('button'); download.type = 'button'; download.id = 'support-download-zip'; download.className = 'ghost'; i18n.text(download, 'Baixar ZIP'); download.disabled = true;
  report.querySelector('.row').append(download);
  const zipStatus = document.createElement('p'); zipStatus.id = 'support-zip-status'; zipStatus.className = 'hint'; zipStatus.setAttribute('role', 'status'); report.append(zipStatus);
  const review = document.createElement('section'); review.className = 'card support-review';
  i18n.html(review, '<h2>Prévia da Issue</h2><p class="hint">O GitHub abrirá com o relato preenchido. Entre na sua conta, anexe o ZIP se desejar e revise antes de publicar.</p><textarea id="support-issue-preview" rows="8" readonly aria-label="Texto que será levado ao GitHub"></textarea><p id="support-long-issue" class="hint" hidden>Este relato é longo para preencher pelo link. Use Copiar texto e cole a descrição na Issue aberta.</p><div class="row"><a id="support-github" class="primary support-github" target="_blank" rel="noopener noreferrer">Abrir Issue no GitHub</a><button type="button" id="support-copy" class="ghost">Copiar texto</button><button type="button" id="support-download-text" class="ghost">Baixar relato .md</button></div><p id="support-share-status" class="hint" role="status"></p>');
  aside.append(review);
  function issueBody() {
    const t = i18n.t;
    return `## ${t('Problema')}\n${get('support-bug-description').value.trim() || t('(Descreva o problema)')}\n\n## ${t('Contexto')}\n- ${t('Área')}: ${t(get('support-bug-area').value)}\n- ${t('Frequência')}: ${t(get('support-bug-frequency').value)}\n- Launcher: ${get('version').textContent}\n\n## ${t('Como reproduzir')}\n${get('support-bug-steps').value.trim() || t('Não informado.')}\n\n## ${t('Resultado esperado')}\n${get('support-bug-expected').value.trim() || t('Não informado.')}\n\n## ${t('Diagnóstico')}\n${t(lastReport ? 'ZIP gerado localmente. Anexar manualmente nesta Issue após revisar.' : 'ZIP de diagnóstico não anexado.')}\n`;
  }
  function sync() {
    const body = issueBody(), title = get('support-bug-title').value.trim();
    get('support-issue-preview').value = body;
    const url = new URL('https://github.com/Vnnc1/MK8-online/issues/new');
    url.searchParams.set('title', title || i18n.t('Relato de problema')); url.searchParams.set('body', body);
    const long = url.href.length > 7000;
    if (long) url.searchParams.delete('body');
    get('support-long-issue').hidden = !long;
    get('support-github').href = url.href;
    download.disabled = !lastReport;
  }
  function valid() {
    for (const id of ['support-bug-title', 'support-bug-description']) { const input = get(id); input.setCustomValidity(input.value.trim() ? '' : i18n.t('Preencha este campo para continuar.')); }
    return form.reportValidity();
  }
  form.oninput = event => { event.target.setCustomValidity?.(''); sync(); };
  form.onchange = sync;
  form.onsubmit = event => event.preventDefault();
  get('support-github').onclick = event => {
    if (!valid()) { event.preventDefault(); return; }
    sync();
    if (!get('open-reports').hidden) {
      event.preventDefault();
      const url = new URL(get('support-github').href);
      action(() => api('support/github', { title: url.searchParams.get('title'), body: url.searchParams.get('body') || '' }));
    }
  };
  get('support-copy').onclick = async () => {
    if (!valid()) return;
    try { await navigator.clipboard.writeText(`# ${get('support-bug-title').value.trim()}\n\n${issueBody()}`); i18n.text(get('support-share-status'), 'Relato copiado. Cole na Issue ou envie pelo canal de sua preferência.'); }
    catch { get('support-issue-preview').focus(); get('support-issue-preview').select(); i18n.text(get('support-share-status'), 'Não foi possível copiar automaticamente. O texto foi selecionado; use Ctrl+C ou Baixar relato .md.'); }
  };
  function saveBlob(blob, name) {
    const url = URL.createObjectURL(blob), link = document.createElement('a');
    link.href = url; link.download = name; link.click(); setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
  get('support-download-text').onclick = () => { if (valid()) saveBlob(new Blob([`# ${get('support-bug-title').value.trim()}\n\n${issueBody()}`], { type: 'text/markdown;charset=utf-8' }), 'mk8-bug-report.md'); };
  get('report').onclick = () => action(async () => {
    get('report').disabled = true; i18n.text(zipStatus, 'Gerando o ZIP de diagnóstico…');
    try {
      const result = await api('report', {}); lastReport = result.path; get('report-path').textContent = result.path;
      i18n.text(zipStatus, 'ZIP pronto. Baixe e anexe à Issue após revisar o conteúdo.'); sync(); return result;
    } catch (error) { i18n.text(zipStatus, `Não foi possível gerar: ${error.message}`); throw error; }
    finally { get('report').disabled = false; }
  });
  download.onclick = async () => {
    download.disabled = true;
    try {
      const response = await fetch('/api/report/download', { headers: { 'X-MK8-Token': token } });
      if (!response.ok) { const failure = await response.json(); throw Error(failure.error || 'Falha ao baixar o ZIP.'); }
      const blob = await response.blob();
      const name = (lastReport || '').split(/[\\/]/).pop();
      saveBlob(blob, /^mk8-report-\d+\.zip$/.test(name) ? name : 'mk8-report.zip');
      i18n.text(zipStatus, blob.size > 25 * 1024 * 1024 ? 'ZIP baixado. Acima de 25 MB: o GitHub não aceita este tamanho como anexo. Compartilhe por outro canal ou envie o relato em texto.' : 'ZIP baixado. Arraste o arquivo para a descrição da Issue no GitHub. Nenhum arquivo foi enviado automaticamente.');
    } catch (error) { i18n.text(zipStatus, `Não foi possível baixar: ${error.message}`); }
    finally { sync(); }
  };
  window.addEventListener('languagechange', sync);
  new MutationObserver(sync).observe(get('report-path'), { childList: true, subtree: true });
  new MutationObserver(sync).observe(get('version'), { childList: true, subtree: true });
  sync();
})();


/* Mii workshop: keep the real composer, profile handlers and renderer. */
(() => {
  const get = id => document.getElementById(id), root = get('miis');
  root.classList.add('mii-guided');
  let state = { loaded: false, creating: true, hasData: false, dirty: false, tab: 'face', profile: null };
  let step = 'name', lastFace = 'face';
  const head = root.querySelector('.mii-head-row');
  i18n.text(head.querySelector('h1'), 'Perfil Mii');
  const saved = document.createElement('section'); saved.className = 'mii-profile-shelf';
  i18n.html(saved, '<label for="mii-saved">Seus Miis</label><div class="mii-profile-picker"></div>');
  saved.querySelector('.mii-profile-picker').append(get('mii-saved'), get('mii-delete'));
  head.after(saved);
  const steps = document.createElement('nav'); steps.className = 'mii-creation-steps'; steps.setAttribute('aria-label', 'Criação do Mii');
  i18n.html(steps, '<button type="button" id="mii-step-name">Nome do Mii</button><button type="button" id="mii-step-customize" disabled>Personalizar Mii</button>');
  saved.after(steps);
  const identity = document.createElement('form'); identity.id = 'mii-identity-form'; identity.className = 'mii-identity';
  i18n.html(identity, '<div id="mii-name-slot"></div><p class="hint" id="mii-name-hint">Obrigatório · de 1 a 10 caracteres.</p><button type="submit" class="primary" id="mii-continue" disabled>Criar e personalizar</button>');
  steps.after(identity);
  get('mii-name-slot').append(root.querySelector('.mii-name'));
  const name = get('mii-name'); name.setAttribute('aria-describedby', 'mii-name-hint'); name.autocomplete = 'off';
  const workshop = document.createElement('section'); workshop.id = 'mii-workshop'; workshop.hidden = true;
  i18n.html(workshop, '<h2 id="mii-workshop-title">Personalize seu Mii</h2>');
  identity.after(workshop);
  const creator = root.querySelector('.mii-creator'), stage = root.querySelector('.mii-stage'), options = root.querySelector('.mii-panel');
  workshop.append(get('mii-library'), creator);
  const figure = document.createElement('div'); figure.className = 'mii-figure';
  stage.prepend(figure); figure.append(get('mii-stage'));
  const missing = document.createElement('div'); missing.id = 'mii-preview-unavailable';
  i18n.html(missing, '<strong>Prévia 3D indisponível</strong><p>Enquanto isso, você pode ajustar e salvar as opções numeradas.</p>');
  figure.append(missing);
  const stageHint = document.createElement('p'); stageHint.className = 'mii-stage-hint'; i18n.text(stageHint, 'Arraste para girar · use a roda para aproximar'); stage.append(stageHint);
  const groups = document.createElement('nav'); groups.className = 'mii-area-tabs'; groups.setAttribute('aria-label', 'Área do Mii');
  i18n.html(groups, '<button type="button" id="mii-area-face">Rosto</button><button type="button" id="mii-area-body">Corpo</button>');
  options.prepend(groups);
  const help = document.createElement('div'); help.className = 'mii-category-help';
  i18n.html(help, '<h3 id="mii-category-title"></h3><p id="mii-category-description"></p>');
  get('mii-tabs').after(help);
  const footer = document.createElement('div'); footer.className = 'mii-workshop-footer';
  i18n.html(footer, '<span id="mii-draft-state" role="status"></span><button type="button" id="mii-next-area" class="ghost">Ajustar corpo</button>');
  footer.append(get('mii-save')); workshop.append(footer);
  const feedback = get('mii-status'); workshop.after(feedback); feedback.classList.add('mii-workflow-status');
  const guides = {
    face: ['Formato e pele', 'Escolha o formato do rosto, o tom de pele e os detalhes de expressão.'],
    hair: ['Cabelo', 'Escolha o penteado, a cor e o lado para o qual ele fica virado.'],
    eyes: ['Olhos', 'Escolha um modelo e uma cor. Depois ajuste tamanho, posição e inclinação.'],
    brows: ['Sobrancelhas', 'Combine o formato e a cor com a expressão que você quer criar.'],
    nose: ['Nariz', 'Escolha o formato e ajuste o tamanho e a altura no rosto.'],
    mouth: ['Boca', 'Defina o formato, a cor e a posição para completar a expressão.'],
    beard: ['Barba e bigode', 'Adicione pelos faciais e ajuste a cor e o tamanho do bigode.'],
    glasses: ['Óculos', 'Escolha a armação, a cor, o tamanho e a posição.'],
    mole: ['Pinta', 'Ative ou desative a pinta e escolha onde ela aparece.'],
    body: ['Corpo e cor favorita', 'Escolha o tipo de corpo, ajuste a altura e o porte e defina a cor favorita.'],
  };
  function choosePart(part) { get('mii-tabs').querySelector(`[data-part="${part}"]`)?.click(); }
  function showStep(next) {
    if (next === 'customize' && !state.hasData) return;
    step = next; render();
  }
  function render() {
    identity.hidden = step !== 'name'; workshop.hidden = step !== 'customize';
    get('mii-step-name').setAttribute('aria-current', step === 'name' ? 'step' : 'false');
    get('mii-step-customize').setAttribute('aria-current', step === 'customize' ? 'step' : 'false');
    get('mii-step-customize').disabled = !state.hasData;
    saved.hidden = !Array.from(get('mii-saved').options).some(option => option.value);
    const saving = get('mii-save').disabled;
    get('mii-saved').disabled = saving || !state.loaded;
    get('mii-delete').disabled = saving || !state.loaded || !get('mii-saved').value;
    get('mii-continue').disabled = !state.loaded || saving;
    i18n.text(get('mii-continue'), state.hasData ? 'Continuar personalizando' : 'Criar e personalizar');
    get('mii-new').disabled = saving || !state.loaded;
    get('mii-import').disabled = saving || !state.loaded;
    get('mii-export').disabled = saving || !state.hasData || state.dirty;
    i18n.text(get('mii-workshop-title'), name.value.trim() ? `Personalize ${name.value.trim()}` : 'Personalize seu Mii');
    const body = state.tab === 'body';
    get('mii-area-face').setAttribute('aria-pressed', String(!body)); get('mii-area-body').setAttribute('aria-pressed', String(body));
    get('mii-tabs').hidden = body;
    for (const button of get('mii-tabs').children) { button.hidden = button.dataset.part === 'body'; button.tabIndex = button.dataset.part === state.tab ? 0 : -1; }
    const guide = guides[state.tab] || guides.face;
    i18n.text(get('mii-category-title'), guide[0]); i18n.text(get('mii-category-description'), guide[1]);
    i18n.text(get('mii-draft-state'), state.dirty ? 'Alterações não salvas.' : '');
    i18n.text(get('mii-next-area'), body ? 'Revisar rosto' : 'Ajustar corpo');
    missing.hidden = get('mii-stage').dataset.head === 'true';
  }
  identity.onsubmit = event => {
    event.preventDefault();
    name.setCustomValidity(name.value.trim() ? '' : i18n.t('Digite um nome para continuar.'));
    if (!identity.reportValidity()) return;
    if (state.hasData) showStep('customize'); else get('mii-save').click();
  };
  name.addEventListener('input', () => { name.setCustomValidity(''); render(); });
  get('mii-step-name').onclick = () => { showStep('name'); name.focus(); };
  get('mii-step-customize').onclick = () => { if (name.value.trim()) showStep('customize'); else { showStep('name'); name.focus(); } };
  get('mii-area-face').onclick = () => choosePart(lastFace); get('mii-area-body').onclick = () => choosePart('body');
  get('mii-next-area').onclick = () => choosePart(state.tab === 'body' ? lastFace : 'body');
  get('mii-tabs').addEventListener('keydown', event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    const buttons = [...get('mii-tabs').children].filter(button => !button.hidden), current = buttons.indexOf(event.target);
    if (current < 0) return;
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1 : (current + (event.key === 'ArrowRight' ? 1 : -1) + buttons.length) % buttons.length;
    event.preventDefault(); buttons[next].click(); buttons[next].focus();
  });
  window.addEventListener('miieditorchange', event => {
    const next = event.detail;
    if (next.hasData && (!state.hasData || next.profile !== state.profile)) step = 'customize';
    if (!next.hasData) step = 'name';
    if (next.tab !== 'body') lastFace = next.tab;
    state = next; render();
  });
  new MutationObserver(render).observe(get('mii-save'), { attributes: true, attributeFilter: ['disabled'] });
  new MutationObserver(render).observe(get('mii-stage'), { attributes: true, attributeFilter: ['data-head'] });
  new MutationObserver(render).observe(get('mii-saved'), { childList: true });
  window.addEventListener('languagechange', render);
  render();
})();

/* A single-key save keeps the Play language choice independent of settings drafts. */
(() => {
  const card = document.getElementById('play-language-panel');
  card.classList.add('game-language-bar', 'card');
  i18n.html(card, '<label for="play-game-language">Idioma do jogo</label><select id="play-game-language" aria-describedby="play-game-language-status" disabled><option>Carregando…</option></select><small id="play-game-language-status" role="status"></small>');
  const select = card.querySelector('select'), status = card.querySelector('small');
  const source = () => document.querySelector('#settings-groups [data-key="language"]');
  let saving = false, message = '', failed = false, signature = '';
  select.onchange = async () => {
    const input = source(), language = select.value;
    if (!input || !settingsLoaded || settingsLocked() || busy) { sync(); return; }
    if (language === settingsBaseline.language) return;
    busy = true; saving = true; settingsSaving = true; message = ''; failed = false;
    updateSettingsLock(); sync();
    try {
      await api('settings', { language });
      input.value = language;
      input.dataset.previous = language;
      settingsBaseline.language = language;
      message = 'Salvo · vale na próxima abertura do jogo.';
    } catch (error) {
      message = 'Não foi possível salvar: ' + error.message; failed = true;
    } finally {
      busy = false; saving = false; settingsSaving = false;
      updateSettingsLock(); sync();
    }
  };
  function sync() {
    const input = source();
    if (input) {
      if (signature !== input.innerHTML) {
        signature = input.innerHTML;
        select.replaceChildren(...[...input.options].map(option => option.cloneNode(true)));
      }
      if (!saving) select.value = input.value;
    }
    select.disabled = !settingsLoaded || settingsLocked();
    const text = saving ? 'Salvando idioma…' : settingsLocked() ? 'Encerre o jogo ou a operação em andamento para alterar.' : message;
    if (status.textContent !== text) i18n.text(status, text);
    card.classList.toggle('has-error', failed);
    card.setAttribute('aria-busy', String(saving));
  }
  new MutationObserver(sync).observe(document.getElementById('settings-fields'), { attributes: true, attributeFilter: ['disabled'] });
  window.addEventListener('gamesettingsloaded', sync);
  window.addEventListener('languagechange', sync);
  document.addEventListener('click', event => {
    if (saving && event.target.closest('#play-main, #play-offline, #play-online')) {
      event.stopImmediatePropagation(); event.preventDefault(); notice('Aguarde o idioma terminar de salvar.');
    }
  }, true);
  sync();
})();
