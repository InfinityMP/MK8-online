"use strict";
const $ = (id) => document.getElementById(id);
const token = document.querySelector('meta[name="mk8-token"]').content;

const main = $("launcher-main");
const scrollTrack = $("main-scrollbar");
const scrollThumb = $("main-scroll-thumb");
let scrollGrabOffset = 0;
function drawMainScrollbar() {
  const range = main.scrollHeight - main.clientHeight;
  scrollTrack.hidden = range <= 0;
  if (scrollTrack.hidden) return;
  const trackHeight = scrollTrack.clientHeight;
  const thumbHeight = Math.min(trackHeight, Math.max(28, trackHeight * main.clientHeight / main.scrollHeight));
  scrollThumb.style.height = `${thumbHeight}px`;
  scrollThumb.style.transform = `translateY(${(trackHeight - thumbHeight) * main.scrollTop / range}px)`;
}
function dragMainScrollbar(event) {
  const travel = scrollTrack.clientHeight - scrollThumb.offsetHeight;
  if (travel <= 0) return;
  const position = event.clientY - scrollTrack.getBoundingClientRect().top - scrollGrabOffset;
  main.scrollTop = position / travel * (main.scrollHeight - main.clientHeight);
}
scrollTrack.addEventListener("pointerdown", event => {
  if (event.button !== 0) return;
  event.preventDefault();
  scrollGrabOffset = event.target === scrollThumb
    ? event.clientY - scrollThumb.getBoundingClientRect().top
    : scrollThumb.offsetHeight / 2;
  scrollTrack.setPointerCapture(event.pointerId);
  dragMainScrollbar(event);
});
scrollTrack.addEventListener("pointermove", event => {
  if (scrollTrack.hasPointerCapture(event.pointerId)) dragMainScrollbar(event);
});
scrollTrack.addEventListener("wheel", event => {
  if (event.ctrlKey) return;
  const unit = event.deltaMode === WheelEvent.DOM_DELTA_PAGE ? main.clientHeight
    : event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 16 : 1;
  main.scrollTop += event.deltaY * unit;
  event.preventDefault();
}, { passive: false });
main.addEventListener("scroll", drawMainScrollbar, { passive: true });
const scrollObserver = new ResizeObserver(drawMainScrollbar);
scrollObserver.observe(main);
for (const section of main.children) scrollObserver.observe(section);

// Only package and key paths are edited here; the other paths (ExeFS, RomFS, fonts…) are found by the launcher.
const fieldNames = ["base_package", "update_package", "prod_keys"];
let savedConfig = {};
let installationFilesDirty = false;
let pendingGameFileSave = false;
let busy = false;
async function api(path, body) {
  const response = await fetch("/api/" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "X-MK8-Token": token, "X-MK8-Language": i18n.language, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const value = await response.json();
  if (!value.ok) throw Error(value.error || "Falha na operação");
  return value.data;
}
let noticeTimer;
function notice(text, error = false) {
  clearTimeout(noticeTimer);
  $("notice").dataset.message = text;
  const popup = $("notice-popup");
  popup.getAnimations().forEach((animation) => animation.cancel());
  popup.hidden = !text;
  i18n.text($("notice"), text);
  $("notice").classList.toggle("error", error);
  popup.classList.toggle("error", error);
  if (text) noticeTimer = setTimeout(() => notice(""), 10000);
  if (text && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    popup.animate([
      { opacity: 0, transform: "translate(-50%, -24px)" },
      { opacity: 1, transform: "translate(-50%, 0)" },
    ], { duration: 220, easing: "cubic-bezier(.2,.8,.2,1)" });
  }
}
$("notice-close").onclick = () => notice("");
let firstMissingField;
document.addEventListener("invalid", event => {
  const field = event.target;
  if (!field.validity.valueMissing) return;
  event.preventDefault();
  field.classList.add("missing-field");
  field.setAttribute("aria-invalid", "true");
  if (firstMissingField) return;
  firstMissingField = field;
  setTimeout(() => {
    const missing = firstMissingField;
    firstMissingField = null;
    notice("Preencha os campos obrigatórios.", true);
    missing.focus();
  }, 0);
}, true);
for (const event of ["input", "change"]) {
  document.addEventListener(event, ({target}) => {
    if (target.classList.contains("missing-field") && !target.validity.valueMissing) {
      target.classList.remove("missing-field");
      target.removeAttribute("aria-invalid");
    }
  });
}
const viewOnly = Symbol("viewOnly");
async function action(fn) {
  if (busy) return;
  busy = true;
  try {
    const result = await fn();
    if (result?.message) notice(result.message);
    if (result !== viewOnly) await refresh();
  } catch (error) {
    notice(error.message, true);
  } finally {
    busy = false;
    if (pendingGameFileSave) saveChangedGameFiles();
  }
}

let pendingPilotPlay;
function clearPilotPlay() {
  pendingPilotPlay = null;
  $("mii-play-prompt").hidden = true;
}
async function withPilot(tab, start) {
  if (await api("mii/active")) return start();
  pendingPilotPlay = { tab, start };
  showTab("miis");
  $("mii-play-prompt").hidden = false;
  $("mii-name").focus();
  return viewOnly;
}
$("mii-play-cancel").onclick = () => {
  const tab = pendingPilotPlay?.tab;
  clearPilotPlay();
  if (tab) showTab(tab);
};
window.addEventListener("launchertabchange", event => {
  if (event.detail !== "miis") clearPilotPlay();
});
window.addEventListener("miireadytoplay", () => {
  if (!pendingPilotPlay) return;
  const { tab, start } = pendingPilotPlay;
  clearPilotPlay();
  showTab(tab);
  action(start);
});
const joinSteam = (lobby, players = 1) => withPilot("session", () => api("steam/join", { lobby, players }));
function config() {
  return {
    ...savedConfig,
    ...Object.fromEntries(fieldNames.map((key) => [key, $(key).value.trim()])),
  };
}
async function saveGameFileConfig() {
  const snapshot = config();
  const result = await api("config", snapshot);
  if (fieldNames.every(key => $(key).value.trim() === snapshot[key])) installationFilesDirty = false;
  return result;
}
function showTab(name) {
  if ($(name).hidden) main.scrollTop = 0;
  document.querySelectorAll("[data-tab]").forEach((item) => {
    const selected = item.dataset.tab === name;
    item.classList.toggle("active", selected);
    item.setAttribute("aria-selected", String(selected));
    $(item.dataset.tab).hidden = !selected;
  });
  if (name === "play") {
    revealPlayBanner();
    updatePlayBanner();
  } else {
    playBanner.classList.remove("revealing");
  }
  window.dispatchEvent(new CustomEvent('launchertabchange', {detail:name}));
  if (name === "settings") return Promise.all([loadGameSettings(), loadGraphics()])
    .catch((error) => notice(error.message, true));
}
document.querySelectorAll("#play .play-shortcuts button").forEach(button => {
  button.onclick = () => {
    const section = button.getAttribute("aria-controls");
    const expand = $(section).hidden;
    for (const option of document.querySelectorAll("#play .play-shortcuts button")) {
      const visible = expand && option === button;
      option.setAttribute("aria-expanded", String(visible));
      $(option.getAttribute("aria-controls")).hidden = !visible;
    }
    if (expand && section === "play-content-panel" && !$("play-mods").hidden) refreshRomfsMods();
  };
});
document
  .querySelectorAll("[data-tab]")
  .forEach((button) =>
    button.addEventListener("click", () => showTab(button.dataset.tab)),
  );
document
  .querySelectorAll("[data-goto]")
  .forEach((el) => (el.onclick = async () => {
    await showTab(el.dataset.goto);
    if (el.dataset.anchor) {
      const target = $(el.dataset.anchor);
      target?.scrollIntoView({ block: "center" });
      if (target?.matches("select")) target.focus({ preventScroll: true });
    }
  }));

/* ---------- Instalação ---------- */
let graphicsCaps, graphicsBusy = false, graphicsTimer = 0, graphicsRequest = 0;
let graphicsTermsVendor = "", graphicsReadVendor = "", graphicsResult = "";
const vendorModes = {fsr3: "amd", fsr4: "amd", dlss: "nvidia"};
function graphicsReady(mode) {
  const caps = graphicsCaps;
  if (!vendorModes[mode]) return true;
  if (!caps) return false;
  if (mode === "dlss") return caps.rtx && caps.nvidia;
  return caps.amd && (mode !== "fsr4" || caps.rdna4) && caps.versions.includes(mode === "fsr3" ? "3.1.6" : "4.1.2");
}
async function loadGraphics() {
  clearTimeout(graphicsTimer);
  const request = ++graphicsRequest;
  const data = await api("graphics");
  if (request !== graphicsRequest) return;
  graphicsBusy = data.running;
  if (data.caps) graphicsCaps = data.caps;
  if (data.error) notice(data.error, true);
  updateGraphics();
  updateSettingsLock();
  if (graphicsBusy) graphicsTimer = setTimeout(() => loadGraphics().catch(e => notice(e.message, true)), 1200);
}
// The temporal upscalers only work below the display resolution (runtime: "display is smaller than render").
const temporalUpscalers = new Set(["fsr3", "fsr4", "dlss"]);
function upscaleHint(mode, resolution, screenHeight) {
  if (!temporalUpscalers.has(mode)) return "";
  if (resolution === "match") return "Com a resolução interna igual à tela, a ampliação só suaviza as bordas. Para ganhar desempenho, use 50% ou 75%.";
  const multiple = Number(resolution);
  if (Number.isInteger(multiple) && multiple >= 1 && 1080 * multiple >= screenHeight)
    return `A resolução interna (${1080 * multiple}p) é igual ou maior que a da tela (${screenHeight}p), então a ampliação não tem efeito. Use 50% ou 75%.`;
  return "";
}
function updateUpscaleHint() {
  const hint = $("upscale-hint");
  if (!hint) return;
  const mode = document.querySelector('[data-key="upscaler"]')?.value;
  const resolution = document.querySelector('[data-key="resolution"]')?.value;
  const message = upscaleHint(mode, resolution, Math.round(screen.height * (window.devicePixelRatio || 1)));
  hint.hidden = !message;
  if (message) i18n.text(hint, message);
}
document.addEventListener("change", (event) => {
  if (["upscaler", "resolution"].includes(event.target?.dataset?.key)) updateUpscaleHint();
});
function updateGraphics() {
  updateUpscaleHint();
  const scaler = document.querySelector('[data-key="upscaler"]'), panel = $("graphics-components");
  if (!panel || !scaler) return;
  $("graphics-linux-fsr").hidden = window.mk8Platform !== "linux";
  if (window.mk8Platform === "linux") {
    for (const option of scaler.options) if (vendorModes[option.value]) option.hidden = option.disabled = true;
    panel.hidden = true;
    return;
  }
  const mode = scaler.value, vendor = vendorModes[mode], caps = graphicsCaps;
  for (const option of scaler.options) {
    if (!vendorModes[option.value]) continue;
    option.disabled = !caps?.gpu || (option.value === "fsr4" && !caps.rdna4) || (option.value === "dlss" && !caps.rtx);
  }
  const unsupported = scaler.selectedOptions[0]?.disabled;
  const missingVersion = vendor === "amd" && caps?.amd && !graphicsReady(mode);
  const needed = !!vendor && !graphicsReady(mode) && !unsupported && !missingVersion;
  $("graphics-install-row").hidden = !needed;
  if (graphicsTermsVendor !== vendor) {
    graphicsTermsVendor = vendor; graphicsReadVendor = "";
    $("graphics-consent").checked = false; $("graphics-license-text").hidden = true;
  }
  const described = mode === "fsr4" && !caps?.rdna4 ? "FSR 4 requer uma GPU AMD RDNA 4 compatível." :
    mode === "dlss" && !caps?.rtx ? "DLSS requer uma GPU RTX compatível." :
    missingVersion ? "A biblioteca AMD não oferece esta versão." :
    needed ? "Instale o componente opcional para usar esta ampliação." : "";
  const info = [caps?.gpu, i18n.t(described)];
  if (caps?.gpu && !caps.rdna4 && !caps.rtx && !described) info.push(i18n.t("FSR 4 requer RDNA 4. DLSS requer RTX."));
  $("graphics-gpu").textContent = info.filter(Boolean).join(" · ");
  $("graphics-consent").disabled = graphicsBusy || !vendor || graphicsReadVendor !== vendor;
  $("graphics-install").disabled = graphicsBusy || !$("graphics-consent").checked || graphicsReadVendor !== vendor;
  i18n.text($("graphics-install"), graphicsBusy ? "Instalando…" : "Instalar componente");
  $("graphics-active").textContent = graphicsResult;
}
let settingsLoaded = false;
let settingsRequest = 0;
let settingsDirty = false;
let settingsBlocked = false;
let settingsSaving = false;
let settingsSyncPending = false;
let settingsBaseline = {};
let fontsLoaded = false;
let fontsSaving = false;
async function loadFontSettings() {
  const data = await api("fonts");
  $("font-mode").disabled = !data.imported;
  $("font-mode").checked = data.enabled;
  fontsLoaded = true;
  updateSettingsLock();
}
async function saveFonts(body) {
  fontsSaving = true;
  updateSettingsLock();
  try { return await api("fonts", body); }
  finally {
    try { await loadFontSettings(); }
    finally { fontsSaving = false; updateSettingsLock(); }
  }
}
$("font-import").onclick = () => action(() => saveFonts({directory: $("font-folder").value.trim()}));
$("font-mode").onchange = () => action(() => saveFonts({enabled: $("font-mode").checked}));
function settingsLocked() {
  return settingsBlocked || settingsSaving || settingsSyncPending || Boolean(gamePid || launchPending);
}
function updateSettingsLock() {
  $("font-fields").disabled = settingsBlocked || fontsSaving || !fontsLoaded;
  const locked = settingsLocked();
  const fields = $("settings-fields");
  const disabled = locked || !settingsLoaded;
  if (fields.disabled !== disabled) fields.disabled = disabled;
  const mode = document.querySelector('[data-key="upscaler"]')?.value;
  const pendingProvider = mode && mode !== settingsBaseline.upscaler && !graphicsReady(mode);
  $("settings-save").disabled = locked || !settingsLoaded || !settingsDirty || pendingProvider;
  const pending = gamePid ? "Encerre o jogo para alterar as configurações."
    : settingsSyncPending ? "Sincronizando configurações…"
    : settingsDirty ? "Alterações não salvas." : "";
  if ($("settings-pending").textContent !== i18n.t(pending)) i18n.text($("settings-pending"), pending);
}
function updateRangeValue(input) {
  const percentage = input.value + "%";
  input.nextElementSibling.textContent = percentage;
  input.setAttribute("aria-valuetext", percentage);
}

function markSettingsDirty() {
  settingsDirty = true;
  updateSettingsLock();
}
function changedGameSettings() {
  const patch = {};
  for (const input of $("settings-groups").querySelectorAll("[data-key]")) {
    const { key, kind } = input.dataset;
    const previous = settingsBaseline[key];
    // Switching USB mode only previews the matching default. Persist actual slider edits.
    if (key === "rumble_intensity" && input.dataset.automatic === "true") continue;
    if (kind === "volume") {
      if (Number(input.value) !== Math.round(Number(previous) * 100))
        patch[key] = String(Number(input.value) / 100);
      continue;
    }
    const value = input.type === "checkbox" ? input.checked ? "1" : "0"
      : input.type === "number" ? String(input.valueAsNumber) : input.value;
    if (value !== previous || (key === "rumble_intensity" && input.dataset.edited === "true")) patch[key] = value;
  }
  return patch;
}
async function loadGameSettings(force = false) {
  const syncing = settingsSyncPending && !force;
  if (!force && (settingsSaving || (settingsLoaded && !syncing && (settingsDirty || gamePid)))) return;
  const request = ++settingsRequest;
  const loadedForPid = gamePid;
  const data = await api("settings");
  if (request !== settingsRequest || loadedForPid !== gamePid) return;
  if (!force && (settingsSaving || (!syncing && settingsDirty))) return;
  const drafts = syncing && settingsDirty ? changedGameSettings() : {};
  if (!settingsLoaded) {
    for (const group of data.groups) {
      const card = document.createElement(group.binding ? "details" : "article");
      card.className = "card settings-group";
      const title = document.createElement(group.binding ? "summary" : "h2");
      i18n.text(title, group.title);
      card.append(title);
      if (group.fields.some((field) => field.key === "split_screen_60fps")) {
        const note = document.createElement("p");
        note.id = "video-runtime-upgrade";
        note.className = "hint";
        i18n.text(note, "Atualize a build usada para jogar para ajustar os 60 FPS em tela dividida.");
        card.append(note);
      }
      if (group.fields.some((field) => field.key === "bloom")) {
        const note = document.createElement("p");
        note.id = "bloom-runtime-upgrade";
        note.className = "hint";
        i18n.text(note, "Atualize o runtime do jogo para ajustar o bloom.");
        card.append(note);
      }
      if (group.fields.some((field) => field.key === "course_music")) {
        const note = document.createElement("p");
        note.id = "music-runtime-upgrade";
        note.className = "hint";
        i18n.text(note, "Atualize a build do jogo para desligar a música das pistas.");
        card.append(note);
      }
      if (group.fields.some((field) => field.key === "stick_deadzone")) {
        const note = document.createElement("p");
        note.id = "deadzone-runtime-upgrade";
        note.className = "hint";
        i18n.text(note, "Atualize a build do jogo para ajustar a zona morta dos analógicos.");
        card.append(note);
      }
      if (group.fields.some((field) => field.key === "rumble_intensity")) {
        const note = document.createElement("p");
        note.id = "vibration-runtime-upgrade";
        note.className = "hint";
        i18n.text(note, "Atualize a build do jogo para ajustar a intensidade da vibração.");
        card.append(note);
      }
      if (group.binding) {
        const reset = document.createElement("button");
        reset.type = "button";
        reset.className = "link";
        i18n.text(reset, "Restaurar mapeamento padrão");
        reset.onclick = () => {
          for (const field of group.fields) {
            const input = document.querySelector('[data-key="' + field.key + '"]');
            input.value = field.default;
            input.dataset.previous = input.value;
          }
          markSettingsDirty();
          window.dispatchEvent(new Event("gamesettingsloaded"));
        };
        card.append(reset);
      }
      const grid = document.createElement("div");
      grid.className = "settings-grid";
      for (const field of group.fields) {
        const label = document.createElement("label");
        const caption = document.createElement("span");
        i18n.text(caption, field.label);
        const input = document.createElement(field.kind === "select" ? "select" : "input");
        input.dataset.key = field.key;
        input.dataset.kind = field.kind;
        input.dataset.choices = field.choices || "";
        if (field.kind === "select") {
          for (const [value, text] of field.options || data.choices[field.choices]) {
            const option = document.createElement("option");
            option.value = value;
            if (field.choices === "keyboard" && value !== "none") option.textContent = text;
            else i18n.text(option, text);
            input.append(option);
          }
        } else if (field.kind === "bool") {
          input.type = "checkbox";
          label.className = "settings-check";
        } else if (field.kind === "percentage" || field.kind === "volume") {
          input.type = "range";
          input.min = "0"; input.max = field.kind === "volume" ? "200" : "100"; input.step = "1";
        } else if (field.kind === "camera_distance") {
          input.type = "number";
          input.min = "75"; input.max = "150"; input.step = "1";
          input.required = true;
        } else if (field.kind === "stick_deadzone") {
          input.type = "number";
          input.min = "0"; input.max = "50"; input.step = "1";
          input.required = true;
        }
        input.oninput = () => {
          if (field.key === "rumble_intensity" && input.dataset.automatic === "true") {
            input.dataset.automatic = "false";
            input.dataset.edited = "true";
          }
          if (field.key === "dualsense_hd") {
            const slider = grid.querySelector('[data-key="rumble_intensity"]');
            if (slider?.dataset.automatic === "true") {
              slider.value = input.checked ? data.dualsense_default : group.fields.find(f => f.key === "rumble_intensity").default;
              updateRangeValue(slider);
            }
          }
          if (input.type === "range") updateRangeValue(input);
          markSettingsDirty();
        };
        input.onchange = () => {
          if (field.choices && input.value !== "none") {
            const other = Array.from(grid.querySelectorAll("[data-key]")).find(
              (item) => item !== input && item.value === input.value);
            if (other) {
              other.value = input.dataset.previous;
              other.dataset.previous = other.value;
            }
          }
          input.dataset.previous = input.value;
          updateGraphics();
          markSettingsDirty();
        };
        label.prepend(caption);
        if (field.kind === "camera_distance") {
          const row = document.createElement("div");
          const controls = document.createElement("div");
          controls.className = "camera-distance-controls";
          i18n.html(controls, '<button type="button" aria-label="Diminuir distância da câmera">◀</button><button type="button" aria-label="Aumentar distância da câmera">▶</button>');
          const [decrease, increase] = controls.children;
          const jump = (delta) => {
            const current = Number.isFinite(input.valueAsNumber) ? input.valueAsNumber : Number(field.default);
            input.value = Math.min(Number(input.max), Math.max(Number(input.min), Math.round(current) + delta));
            input.dispatchEvent(new Event("input", {bubbles: true}));
          };
          decrease.onclick = () => jump(-10);
          increase.onclick = () => jump(10);
          input.onkeydown = (event) => {
            if (event.key === "ArrowUp" || event.key === "ArrowDown") {
              event.preventDefault();
              jump(event.key === "ArrowUp" ? 10 : -10);
            }
          };
          input.id = "config-field-camera_distance";
          label.htmlFor = input.id;
          controls.insertBefore(input, increase);
          row.append(label, controls);
          grid.append(row);
        } else if (input.type === "range") {
          const range = document.createElement("span");
          range.className = "settings-range";
          const value = document.createElement("output");
          value.setAttribute("aria-hidden", "true");
          range.append(input, value);
          label.append(range);
          grid.append(label);
        } else {
          label.append(input);
          grid.append(label);
        }
        if (field.key === "upscaler") {
          const linuxFsr = document.createElement("button");
          linuxFsr.id = "graphics-linux-fsr";
          linuxFsr.type = "button";
          linuxFsr.className = "graphics-components link";
          linuxFsr.hidden = true;
          i18n.text(linuxFsr, "Configurar FSR 3 ou FSR 4 na página FSR");
          linuxFsr.onclick = () => showTab("fsr");
          grid.append(linuxFsr);
          const panel = document.createElement("div");
          panel.id = "graphics-components"; panel.className = "graphics-components";
          i18n.html(panel, `<small id="graphics-gpu"></small><small id="graphics-active" role="status"></small>
            <small id="upscale-hint" class="upscale-hint" role="status" hidden></small>
            <div id="graphics-install-row" hidden>
              <button id="graphics-license" type="button" class="link">Ler a licença</button>
              <pre id="graphics-license-text" hidden tabindex="0"></pre>
              <label><input id="graphics-consent" type="checkbox" disabled> Aceito a licença do componente</label>
              <button id="graphics-install" type="button" disabled>Instalar componente</button>
            </div>`);
          grid.append(panel);
          panel.querySelector("#graphics-license").onclick = async () => {
            const vendor = vendorModes[input.value];
            try {
              const result = await api("graphics/license", {vendor});
              if (vendor !== vendorModes[input.value]) return;
              $("graphics-license-text").textContent = result.text;
              $("graphics-license-text").hidden = false;
              graphicsReadVendor = vendor; updateGraphics();
            } catch (e) { notice(e.message, true); }
          };
          panel.querySelector("#graphics-consent").onchange = updateGraphics;
          panel.querySelector("#graphics-install").onclick = () => action(async () => {
            await api("graphics/install", {vendor: vendorModes[input.value], accept_terms: $("graphics-consent").checked});
            await loadGraphics();
          });
        }
      }
      card.append(grid);
      $("settings-groups").append(card);
    }
    settingsLoaded = true;
  }
  const previousSettings = settingsBaseline;
  settingsBaseline = data.values;
  const splitUnsupported = data.split_screen_60fps_supported === false;
  $("video-runtime-upgrade").hidden = !splitUnsupported;
  const bloomUnsupported = data.bloom_supported === false;
  $("bloom-runtime-upgrade").hidden = !bloomUnsupported;
  const vibrationUnsupported = data.rumble_intensity_supported === false;
  const vibrationUpgrade = $("vibration-runtime-upgrade");
  if (vibrationUpgrade) vibrationUpgrade.hidden = !vibrationUnsupported;
  const deadzoneUnsupported = data.stick_deadzone_supported === false;
  const deadzoneUpgrade = $("deadzone-runtime-upgrade");
  if (deadzoneUpgrade) deadzoneUpgrade.hidden = !deadzoneUnsupported;
  const musicUnsupported = data.course_music_supported === false;
  const musicUpgrade = $("music-runtime-upgrade");
  if (musicUpgrade) musicUpgrade.hidden = !musicUnsupported;
  let keptDraft = false;
  for (const input of $("settings-groups").querySelectorAll("[data-key]")) {
    if (input.dataset.key === "split_screen_60fps") input.disabled = splitUnsupported;
    else if (input.dataset.key === "bloom") input.disabled = bloomUnsupported;
    else if (input.dataset.key === "dualsense_hd") {
      input.disabled = !data.dualsense_hd_supported;
      input.title = input.disabled ? i18n.t("Atualize a build do jogo no Windows para usar a vibração HD do DualSense.") : "";
    }
    else if (input.dataset.key === "rumble_intensity") input.disabled = vibrationUnsupported;
    else if (input.dataset.key === "course_music") input.disabled = musicUnsupported;
    else if (input.dataset.key === "stick_deadzone") input.disabled = deadzoneUnsupported;
    const value = data.values[input.dataset.key];
    if (!input.disabled && input.dataset.key in drafts && value === previousSettings[input.dataset.key]) {
      keptDraft = true;
      continue;
    }
    if (input.dataset.key === "rumble_intensity") {
      // Keep the preview with an unsaved USB toggle across a game-exit refresh.
      if (data.rumble_automatic && input.dataset.automatic === "true" &&
          "dualsense_hd" in drafts && data.values.dualsense_hd === previousSettings.dualsense_hd) continue;
      input.dataset.automatic = String(data.rumble_automatic);
      delete input.dataset.edited;
    }
    if (input.type === "checkbox") input.checked = value !== "0";
    else {
      if (input.tagName === "SELECT" && !Array.from(input.options).some((option) => option.value === value)) {
        const option = document.createElement("option");
        option.value = value; option.textContent = value;
        input.append(option);
      }
      input.value = input.dataset.kind === "volume" ? Number(value) * 100 : value;
      input.dataset.previous = input.value;
      if (input.type === "range") updateRangeValue(input);
    }
  }
  settingsDirty = keptDraft;
  if (syncing) settingsSyncPending = false;
  updateGraphics();
  updateSettingsLock();
  window.dispatchEvent(new Event("gamesettingsloaded"));
}
$("game-settings").onsubmit = (event) => {
  event.preventDefault();
  if (!settingsLoaded || settingsLocked()) return;
  action(async () => {
    const patch = changedGameSettings();
    settingsSaving = true;
    updateSettingsLock();
    try {
      const result = await api("settings", patch);
      await loadGameSettings(true);
      return result;
    } finally {
      settingsSaving = false;
      updateSettingsLock();
    }
  });
};
const steps = ["step-tools", "step-files", "step-build"];
const userOpened = new Set();
function openStep(id, open) {
  const step = $(id);
  step.classList.toggle("open", open);
  step.querySelector(".step-head").setAttribute("aria-expanded", String(open));
}
steps.forEach((id) => {
  $(id).querySelector(".step-head").onclick = () => {
    const open = !$(id).classList.contains("open");
    if (open) userOpened.add(id);
    else userOpened.delete(id);
    openStep(id, open);
  };
});
document.querySelectorAll(".stepper li").forEach((item) => {
  item.onclick = () => {
    userOpened.add(item.dataset.step);
    openStep(item.dataset.step, true);
    $(item.dataset.step).scrollIntoView({ behavior: "smooth", block: "start" });
  };
});
document.querySelectorAll("[data-log]").forEach((button) => {
  button.onclick = () => {
    const log = $(button.dataset.log);
    log.hidden = !log.hidden;
    i18n.text(button, log.hidden ? "Ver log" : "Ocultar log");
    if (!log.hidden) log.scrollTop = log.scrollHeight;
  };
});
function setStep(stage, pill, state, text) {
  if (stage && $(stage)) $(stage).dataset.state = state;
  i18n.text($(pill), text);
}
function percentText(value) {
  return Math.floor(value) + "%";
}
function clock(seconds) {
  seconds = Math.max(0, Math.round(seconds));
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  const two = (n) => String(n).padStart(2, "0");
  return (h ? h + ":" + two(m) : two(m)) + ":" + two(s);
}
function minutes(seconds) {
  if (seconds < 60) return i18n.t("menos de 1 min");
  const m = Math.round(seconds / 60);
  return m < 60 ? "~" + m + " min" : "~" + Math.floor(m / 60) + " h " + (m % 60) + " min";
}

$("setup-start").onclick = () => action(() => api("setup", {}));
$("setup-cancel").onclick = () => action(() => api("setup/cancel", {}));
function saveChangedGameFiles() {
  pendingGameFileSave = busy;
  return action(async () => {
    await i18n.ready;
    if (usingFolder()) {
      return $("game-folder").value.trim() ? selectGameFolder() : viewOnly;
    }
    await saveGameFileConfig();
    return { message: "Arquivos salvos." };
  });
}
function gameFilesEdited() {
  installationFilesDirty = true;
  $("folder-checks").hidden = true;
  window.dispatchEvent(new Event("installationfileschange"));
}
function showGameSource() {
  const folder = usingFolder();
  $("package-files").hidden = folder;
  $("folder-mode").hidden = !folder;
  $("tile-keys").hidden = folder && !$("prepare-dlc-package").value.trim();
}
for (const key of [...fieldNames, "game-folder"]) {
  $(key).addEventListener("change", saveChangedGameFiles);
  $(key).addEventListener("input", gameFilesEdited);
}
for (const key of ["source-packages", "source-folder"]) {
  $(key).addEventListener("change", () => {
    showGameSource();
    gameFilesEdited();
    saveChangedGameFiles();
  });
}
$("prepare-dlc-package").addEventListener("input", showGameSource);
document.querySelectorAll("[data-browse]").forEach((button) => {
  button.onclick = () =>
    action(async () => {
      const input = $(button.dataset.browse);
      const result = await api("browse", {
        kind: button.dataset.kind,
        language: i18n.language,
        title: button.getAttribute("aria-label"),
        current: input.value.trim(),
      });
      if (!result.path) return { message: "Nenhum arquivo selecionado." };
      input.value = result.path;
      if (input.id === "mod-zip") {
        input.dispatchEvent(new Event("input", { bubbles: true }));
        return viewOnly;
      }
      if (input.id === "save-import-source") return { message: "Pasta selecionada." };
      if (input.id === "font-folder") return { message: "Pasta selecionada." };
      if (input.id === "game-folder") return selectGameFolder();
      if (input.id.startsWith("dlc-")) {
        await refreshDlcFiles();
        return { message: "Arquivo selecionado." };
      }
      if (input.id === "ctgp-source") return { message: "Pasta selecionada." };
      if (input.id === "prepare-dlc-package") {
        showGameSource();
        return { message: "Arquivo selecionado." };
      }
      if (input.id === "fsr-provider" || input.id === "fsr-dxc") {
        return await window.mk8Fsr.afterBrowse(input.id);
      }
      if (usingFolder()) await selectGameFolder();
      else await saveGameFileConfig();
      return { message: "Arquivo selecionado." };
    });
});
async function selectGameFolder() {
  const path = $("game-folder").value.trim();
  if (!path) return viewOnly;
  const keys = $("prepare-dlc-package").value.trim() ? $("prod_keys").value.trim() : undefined;
  const result = await api("game-folder", { path, prod_keys: keys });
  savedConfig = result.config;
  if (usingFolder() && $("game-folder").value.trim() === path &&
      (keys === undefined || $("prod_keys").value.trim() === keys)) installationFilesDirty = false;
  return result;
}
function usingFolder() {
  return $("source-folder").checked;
}
function gameFilesReady(status) {
  if (installationFilesDirty) return false;
  return usingFolder()
    ? Boolean($("game-folder").value.trim() && status.files.folder && status.checks.every(check => check.ok))
    : status.files.ready;
}
function renderFolderChecks(status) {
  const panel = $("folder-checks");
  panel.hidden = !usingFolder() || !status.files.folder || installationFilesDirty;
  if (panel.hidden) return;

  const byName = (name) => status.checks.find(check => check.name === name);
  const architecture = byName("Arquitetura do executável");
  const missingModules = status.checks
    .filter(check => !check.ok && check.name.startsWith("ExeFS / "))
    .map(check => check.name.slice("ExeFS / ".length));
  const executable = architecture?.ok && missingModules.length
    ? { ok: false, detail: "Arquivos ausentes em exefs: " + missingModules.join(", ") + "." }
    : architecture;
  for (const [name, check] of [
    ["architecture-state", executable],
    ["romfs-state", byName("RomFS extraído")],
    ["folder-version-state", byName("Versão do jogo extraído")],
  ]) {
    const field = $(name);
    field.parentElement.dataset.ok = String(Boolean(check?.ok));
    i18n.text(field, check?.detail || "");
  }
}
$("build").onclick = () =>
  action(async () => {
    if (usingFolder()) await selectGameFolder();
    else if (!fieldNames.some((key) => $(key).value.trim()) && !$("game-folder").value.trim())
      await api("config", { ...config(), base_package: "", update_package: "" });
    else await api("config", config());
    samples = [];
    const result = await api("prepare", { dlc_package: $("prepare-dlc-package").value.trim() });
    userOpened.delete("step-build");
    openStep("step-build", true);
    window.dispatchEvent(new Event("installationpreparing"));
    return result;
  });
$("cancel").onclick = () =>
  action(async () => {
    if (!confirm(i18n.t("Cancelar a build? O que já foi feito é reaproveitado na próxima vez."))) return { message: "A build continua." };
    return api("build/cancel", {});
  });
$("go-play").onclick = () => showTab("play");
const addonTabs = [...document.querySelectorAll("[data-play-addon]")];
for (const button of addonTabs) {
  button.onclick = () => {
    for (const tab of addonTabs) {
      const selected = tab === button;
      tab.setAttribute("aria-pressed", String(selected));
      $(tab.getAttribute("aria-controls")).hidden = !selected;
    }
    if (button.dataset.playAddon === "fonts") loadFontSettings().catch(error => notice(error.message, true));
    if (button.dataset.playAddon === "mods") refreshRomfsMods();
  };
}
let modsLocked = false;
let savingMod = false;
let modsRequest = 0;
let modsImporting = false;
let modsCrash = false;
let editModId = null;
let deleteModId = null;
const modsList = $("romfs-mods-list");
const modEditDialog = $("mod-edit-dialog");
const modCrashDialog = $("mod-crash-dialog");
let crashDialogShown = false;

function showModCrash(result) {
  if (!result) {
    crashDialogShown = false;
    return;
  }
  if (crashDialogShown || document.querySelector("dialog[open]")) return;
  const detail = !result.disabled
    ? "Estes mods estavam ativos durante a falha registrada no log do jogo. Confira-os na lista de mods RomFS."
    : result.confirmed
      ? "Os mods a seguir causaram uma falha que foi registrada no log do jogo. Eles foram desativados. Verifique se todos os mods são compatíveis com a versão mais recente do jogo."
      : "Estes mods estavam ativos durante a falha registrada no log do jogo. A causa não pôde ser isolada, então eles foram desativados. Verifique se todos os mods são compatíveis com a versão mais recente do jogo.";
  i18n.text($("mod-crash-detail"), detail);
  $("mod-crash-list").replaceChildren(...result.mods.map(name => {
    const item = document.createElement("li");
    item.textContent = name;
    return item;
  }));
  crashDialogShown = true;
  modCrashDialog.showModal();
}

$("mod-crash-ok").onclick = () => modCrashDialog.close();
$("mod-crash-log").onclick = () => {
  modCrashDialog.close();
  showTab("support");
  const drawer = $("game-log").closest("details");
  drawer.open = true;
  drawer.scrollIntoView({ block: "start" });
  drawer.querySelector("summary").focus({ preventScroll: true });
};
modCrashDialog.addEventListener("close", () => {
  api("mods/crash/ack", {}).catch(error => notice(error.message, true));
});
const modDeleteDialog = $("mod-delete-dialog");

function modButton(label, action, id, onclick, icon) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = action === "delete" ? "ghost mod-delete" : "ghost";
  button.dataset.modId = id;
  button.dataset.modAction = action;
  if (icon) {
    button.textContent = icon;
    button.setAttribute("aria-label", label);
    button.title = label;
    i18n.register(button);
  } else i18n.text(button, label);
  button.onclick = onclick;
  return button;
}

function focusMod(id, action) {
  if (!id || document.activeElement !== document.body) return;
  const controls = [...$("romfs-mods-rows").querySelectorAll("[data-mod-id]")];
  const available = controls.filter(control => control.dataset.modId === id && !control.matches(":disabled"));
  (available.find(control => control.dataset.modAction === action) || available[0])?.focus();
}

function renderRomfsMods({ mods, crashed, recovery }) {
  const focused = document.activeElement?.dataset;
  const flagged = new Set(crashed);
  $("romfs-mods-rows").replaceChildren(...mods.map(({ id, enabled }, index) => {
    const row = document.createElement("tr");
    const orderCell = row.insertCell();
    const order = document.createElement("div");
    order.className = "mod-order";
    const position = document.createElement("span");
    position.textContent = String(index + 1);
    const up = modButton("Mover para cima", "up", id, () => updateRomfsMods({ action: "up", id }), "↑");
    const down = modButton("Mover para baixo", "down", id, () => updateRomfsMods({ action: "down", id }), "↓");
    up.disabled = index === 0;
    down.disabled = index === mods.length - 1;
    order.append(position, up, down);
    orderCell.append(order);

    const name = document.createElement("th");
    name.scope = "row";
    const modName = document.createElement("span");
    modName.id = "romfs-mod-name-" + index;
    modName.dataset.userContent = "";
    modName.textContent = id;
    name.append(modName);
    if (flagged.has(id)) {
      const flag = document.createElement("span");
      flag.className = "mod-flag";
      i18n.text(flag, "Ativo na última falha");
      name.append(flag);
    }
    row.append(name);

    const toggle = document.createElement("input");
    toggle.type = "checkbox";
    toggle.className = "addon-switch";
    toggle.setAttribute("role", "switch");
    toggle.setAttribute("aria-labelledby", modName.id);
    toggle.dataset.modId = id;
    toggle.dataset.modAction = "toggle";
    toggle.checked = enabled;
    toggle.onchange = async () => {
      if (!await updateRomfsMods({ id, enabled: toggle.checked })) toggle.checked = enabled;
    };
    row.insertCell().append(toggle);

    const actions = document.createElement("div");
    actions.className = "mod-actions";
    actions.append(modButton("Renomear", "rename", id, () => openModEditor(id)),
      modButton("Excluir", "delete", id, () => {
        deleteModId = id;
        $("mod-delete-error").hidden = true;
        i18n.text($("mod-delete-warning"), `Tem certeza de que deseja excluir o mod ${id}? Isso não pode ser desfeito.`);
        modDeleteDialog.showModal();
      }));
    row.insertCell().append(actions);
    return row;
  }));
  $("mods-recovery").hidden = !recovery;
  $("romfs-mods-table").hidden = !mods.length;
  $("romfs-mods-empty").hidden = mods.length > 0;
  modsList.disabled = modsLocked || savingMod;
  focusMod(focused?.modId, focused?.modAction);
}

async function refreshRomfsMods() {
  if (savingMod) return;
  const request = ++modsRequest;
  try {
    const mods = await api("mods");
    if (request === modsRequest) renderRomfsMods(mods);
  } catch (error) {
    if (request === modsRequest) notice(error.message, true);
  }
}

async function updateRomfsMods(change, errorField) {
  if (savingMod || modsLocked) return false;
  savingMod = true;
  ++modsRequest;
  modsList.disabled = true;
  renderStartButton();
  try {
    if (change.action === "import") {
      await api("mods/import", { name: change.name, path: change.path });
      updateModImport({ state: "running" });
    } else {
      renderRomfsMods(await api("mods", change));
    }
    return true;
  } catch (error) {
    if (errorField) {
      errorField.hidden = false;
      i18n.text(errorField, error.message, { translateFields: true });
    } else notice(error.message, true);
    return false;
  } finally {
    savingMod = false;
    modsList.disabled = modsLocked || modsImporting;
    renderStartButton();
    focusMod(change.id, change.action || "toggle");
  }
}

function updateModImport(job) {
  if (!job) return;
  const wasInstalling = modsImporting;
  modsImporting = job.state === "running";
  const status = $("romfs-mod-import-status");
  status.hidden = !modsImporting && !["done", "failed"].includes(job.state);
  status.classList.toggle("error", job.state === "failed");
  const message = { running: "Instalando mod RomFS…", done: "Mod instalado. Ative-o na lista para usar.", failed: job.detail };
  i18n.text(status, message[job.state] || "", { translateFields: true });
  if (wasInstalling && !modsImporting) refreshRomfsMods();
}

function openModEditor(id = null) {
  editModId = id;
  $("mod-edit-error").hidden = true;
  $("mod-zip-fields").hidden = id !== null;
  $("mod-zip").disabled = id !== null;
  $("mod-name").value = id || "";
  $("mod-zip").value = "";
  for (const field of [$("mod-name"), $("mod-zip")]) {
    field.classList.remove("missing-field");
    field.removeAttribute("aria-invalid");
  }
  i18n.text($("mod-edit-title"), id === null ? "Instalar de um ZIP" : "Renomear mod");
  i18n.text($("mod-edit-submit"), id === null ? "Instalar" : "Salvar");
  modEditDialog.showModal();
  $("mod-name").focus();
}

$("install-mod").onclick = () => openModEditor();
$("mod-edit-cancel").onclick = () => { if (!savingMod) modEditDialog.close(); };
$("mod-delete-cancel").onclick = () => { if (!savingMod) modDeleteDialog.close(); };
for (const dialog of [modEditDialog, modDeleteDialog])
  dialog.addEventListener("cancel", event => { if (savingMod) event.preventDefault(); });
for (const input of ["mod-name", "mod-zip"])
  $(input).addEventListener("invalid", () => {
    $("mod-edit-error").hidden = false;
    i18n.text($("mod-edit-error"), "Preencha os campos obrigatórios.");
  });
$("mod-edit-form").onsubmit = async event => {
  event.preventDefault();
  const name = $("mod-name").value.trim();
  const change = editModId === null ? { action: "import", name, path: $("mod-zip").value.trim() }
    : { action: "rename", id: editModId, name };
  if (await updateRomfsMods(change, $("mod-edit-error"))) {
    modEditDialog.close();
    focusMod(name, "rename");
  }
};
$("mod-delete-confirm").onclick = async () => {
  if (await updateRomfsMods({ action: "delete", id: deleteModId }, $("mod-delete-error"))) modDeleteDialog.close();
};
$("recover-mods").onclick = async () => {
  if (await updateRomfsMods({ action: "recover" })) {
    $("review-crashed-mods").hidden = true;
    notice("Mods sinalizados desativados.");
  }
};
$("review-crashed-mods").onclick = () => {
  if ($("play-content-panel").hidden) $("play-content").click();
  addonTabs.find(button => button.dataset.playAddon === "mods").click();
  $("play-mods").scrollIntoView({ block: "nearest" });
};
$("refresh-mods").onclick = refreshRomfsMods;
window.addEventListener("launchertabchange", event => {
  if (event.detail === "play" && !$("play-content-panel").hidden && !$("play-mods").hidden) refreshRomfsMods();
});
let dlcReplace = false;
let lastDlcImport = "idle";
let dlcFilesVersion = 0;
let dlcFilesTimer;
async function refreshDlcFiles() {
  const version = ++dlcFilesVersion;
  const packagePath = $("dlc-package").value.trim();
  const keys = $("dlc-keys").value.trim();
  const files = await api("dlc/files", { package: packagePath, keys });
  if (version !== dlcFilesVersion || packagePath !== $("dlc-package").value.trim()
      || keys !== $("dlc-keys").value.trim()) return;
  $("tile-dlc-package").dataset.ok = String(files.package_ok);
  $("tile-dlc-keys").dataset.ok = String(files.keys_ok);
  i18n.text($("dlc-keys-hint"), files.keys_ok && files.keys_detected
    ? "Encontrado automaticamente: " + files.keys : "Chaves do seu console para importar o DLC");
}
for (const id of ["dlc-package", "dlc-keys"]) {
  $(id).addEventListener("input", () => {
    ++dlcFilesVersion;
    $("tile-dlc-package").dataset.ok = "false";
    $("tile-dlc-keys").dataset.ok = "false";
    clearTimeout(dlcFilesTimer);
    dlcFilesTimer = setTimeout(() => refreshDlcFiles().catch((error) => notice(error.message, true)), 200);
  });
}
$("dlc-change").onclick = () => action(async () => {
  dlcReplace = !dlcReplace;
  await refresh();
  $(dlcReplace ? "dlc-package" : "dlc-change").focus();
  return viewOnly;
});
$("dlc-import").onclick = () => action(async () => {
  const result = await api("dlc/import", {
    package: $("dlc-package").value.trim(), keys: $("dlc-keys").value.trim(), reinstall: dlcReplace,
  });
  lastDlcImport = "running";
  return result;
});
$("ctgp-import").onclick = () => action(async () => {
  const source = $("ctgp-source").value.trim();
  if (!source) throw new Error(i18n.t("Selecione a pasta extraída do CTGP Deluxe."));
  const layout = $("ctgp-layout").value;
  const result = await api("ctgp/import", { source, reinstall: !!lastCtgp?.installed, layout });
  lastCtgpImport = "running";
  return result;
});
let lastCtgp = null;
$("ctgp-layout").addEventListener("change", () => { $("ctgp-layout").dataset.touched = "1"; });
let lastCtgpImport = "idle";
for (const pack of ["dlc", "ctgp"]) {
  const select = $(`${pack}-enabled`);
  select.onchange = async () => {
    if (busy) { select.checked = select.dataset.savedValue === "true"; return; }
    select.disabled = true;
    select.dataset.saving = "";
    await action(async () => {
      const result = await api(`${pack}/toggle`, { enabled: select.checked });
      notice(result.message);
      return viewOnly;
    });
    delete select.dataset.saving;
    await refresh().catch(error => notice(error.message, true));
  };
}

function renderContentPreference(id, content, busyNow) {
  const select = $(id);
  if ("saving" in select.dataset) return;
  const ready = content.state === "ready" && content.installed;
  const canDisableDamagedDlc = id === "dlc-enabled" && content.state === "invalid" && content.enabled;
  const canToggle = ready || canDisableDamagedDlc;
  select.checked = canToggle && content.enabled;
  select.dataset.savedValue = String(select.checked);
  select.disabled = busyNow || !canToggle;
}

// CTGP Deluxe: an optional course pack, imported from the player's own copy and switched on or off here.
function renderCtgp(status, busyNow, running) {
  const ctgp = status.ctgp || { state: "unprepared", installed: false, enabled: false };
  lastCtgp = ctgp;
  if (lastCtgpImport === "running" && status.ctgp_import?.state === "done") $("ctgp-source").value = "";
  lastCtgpImport = status.ctgp_import?.state || "idle";
  renderContentPreference("ctgp-enabled", ctgp, busyNow);
  $("ctgp-source").disabled = busyNow;
  $("ctgp-layout").disabled = busyNow || ctgp.state === "unprepared" || ctgp.state === "unsupported";
  if (ctgp.installed && ctgp.layout && document.activeElement !== $("ctgp-layout") && !$("ctgp-layout").dataset.touched)
    $("ctgp-layout").value = ctgp.layout;
  const dlcOn = status.dlc?.installed && status.dlc.enabled;
  $("ctgp-import").disabled = busyNow || ctgp.state === "unprepared" || ctgp.state === "unsupported";
  i18n.text($("ctgp-import"), ctgp.state === "ready" ? "Importar novamente…"
    : ctgp.state === "invalid" ? "Reparar importação…" : "Importar CTGP…");
  i18n.text($("ctgp-hint"), status.game_pid ? "Feche o jogo para alterar o CTGP."
    : running ? "Montando o pacote de pistas. Aguarde."
    : ctgp.state === "unsupported" ? "Atualize a build para usar o CTGP."
    : ctgp.state === "unprepared" ? "Prepare o jogo antes de importar o CTGP."
    : ctgp.state === "invalid" ? ctgp.detail
    : ctgp.installed && ctgp.layout === "added" ? (ctgp.enabled
      ? "{0} pistas do CTGP em 16 copas novas; as originais continuam nas copas delas. Vale ao iniciar o jogo."
      : "Jogo original. Ative para jogar as {0} pistas do CTGP em copas novas.").replace("{0}", String(ctgp.courses))
    : ctgp.installed && ctgp.enabled && ctgp.layout?.startsWith("dlc") && !dlcOn
      ? "As copas do CTGP ficam no lugar das do DLC: importe e ative o Booster Course Pass para vê-las."
    : ctgp.installed && ctgp.layout?.startsWith("dlc") ? (ctgp.enabled
      ? "{0} pistas do CTGP nas copas do DLC; o jogo base continua original. Vale ao iniciar o jogo."
      : "Jogo original. Ative para jogar as {0} pistas do CTGP.").replace("{0}", String(ctgp.courses))
    : ctgp.installed ? (ctgp.enabled ? "{0} pistas do CTGP no lugar das originais. Vale ao iniciar o jogo."
      : "Jogo original. Ative para jogar as {0} pistas do CTGP.").replace("{0}", String(ctgp.courses))
    : "Importe a pasta extraída do ZIP oficial do CTGP Deluxe.");
  const failed = status.ctgp_import?.state === "failed";
  i18n.text($("ctgp-detail"), failed ? status.ctgp_import.detail
    : ctgp.installed && !ctgp.names_verified ? "Versão do CTGP diferente da 1.1.1: os nomes das pistas podem não corresponder." : "", { translateFields: true });
  $("ctgp-detail").classList.toggle("error", failed || ctgp.state === "invalid");
}

// Progress of the running build: smoothed estimate from the recent rate and the average rate so far.
let samples = [];
let lastBuild = null;
function remaining(build) {
  if (!build.started_ms) return null;
  const now = Date.now();
  const elapsed = (now - build.started_ms) / 1000;
  const p = build.percent;
  samples.push({ t: now, p });
  samples = samples.filter((s) => now - s.t < 240000);
  if (elapsed < 40 || p < 1.5) return null;
  const average = p / elapsed;
  const first = samples[0];
  const recent = now - first.t > 30000 && p > first.p ? (p - first.p) / ((now - first.t) / 1000) : average;
  const rate = 0.5 * average + 0.5 * recent;
  return rate > 0 ? (100 - p) / rate : null;
}
function tick() {
  const build = lastBuild;
  if (!build || build.state !== "running" || !build.started_ms) return;
  const elapsed = (Date.now() - build.started_ms) / 1000;
  i18n.text($("build-elapsed"), clock(elapsed));
}
setInterval(tick, 1000);

function renderInstall(status) {
  const setup = status.setup;
  const build = status.build;
  const files = status.files;
  const setupRunning = setup.state === "running";
  const setupInterrupted = setup.state === "failed" || setup.state === "cancelled";
  const buildRunning = build.state === "running";
  const dlcRunning = status.dlc_import?.state === "running";
  const ctgpRunning = status.ctgp_import?.state === "running";
  const busyNow = setupRunning || buildRunning || dlcRunning || ctgpRunning || !!status.game_pid || !!status.session.steam_active;
  settingsBlocked = busyNow;
  const dlc = status.dlc || { state: "unprepared", installed: false, enabled: false };
  if (lastDlcImport === "running" && status.dlc_import?.state === "done") dlcReplace = false;
  lastDlcImport = status.dlc_import?.state || "idle";
  renderContentPreference("dlc-enabled", dlc, busyNow);
  updateSettingsLock();
  $("dlc-import").disabled = busyNow || !(status.candidate || status.installed) || dlc.state === "unsupported";
  $("dlc-import").hidden = dlc.state === "ready" && !dlcReplace;
  $("dlc-change").hidden = dlc.state !== "ready";
  $("dlc-change").disabled = busyNow;
  $("dlc-change").setAttribute("aria-expanded", String(dlcReplace && dlc.state === "ready"));
  i18n.text($("dlc-change"), dlcReplace ? "Cancelar" : "Reinstalar ou selecionar outro NSP/NSZ");
  i18n.text($("dlc-import"), dlc.state === "ready" ? "Reinstalar DLC…"
    : dlc.state === "invalid" ? "Reparar importação…" : "Importar DLC NSP/NSZ…");
  $("dlc-files").hidden = dlc.state === "ready" && !dlcReplace;
  for (const id of ["dlc-package", "dlc-keys"]) $(id).disabled = busyNow;
  document.querySelectorAll("[data-browse]").forEach((button) => (button.disabled = busyNow));
  i18n.text($("dlc-hint"), status.game_pid ? "Feche o jogo para alterar o conteúdo adicional."
    : dlcRunning ? "Verificando e importando o DLC. Aguarde."
    : setupRunning || buildRunning ? "Aguarde a operação atual terminar."
    : dlc.state === "unsupported" ? "Atualize a build para usar DLC."
    : dlc.state === "unprepared" ? "Prepare o jogo antes de importar DLC."
    : "A preferência vale ao iniciar o jogo. Desativar mantém os arquivos e os saves.");
  i18n.text($("dlc-detail"), status.dlc_import?.state === "failed" ? status.dlc_import.detail : dlc.detail || "", { translateFields: true });
  $("dlc-detail").classList.toggle("error", status.dlc_import?.state === "failed" || dlc.state === "invalid");
  renderCtgp(status, busyNow, ctgpRunning);
  lastBuild = build;
  document
    .querySelectorAll("[data-browse]")
    .forEach((button) => (button.hidden = !status.native_dialogs));

  // 1. Ferramentas
  let toolsState;
  if (setupRunning) {
    const running = setup.steps.find((s) => s.state === "running");
    const pct = setup.total ? ((setup.completed + 0.4) / setup.total) * 100 : 5;
    $("tools-meter").hidden = false;
    i18n.text($("tools-now"), running ? running.name : "Preparando…");
    i18n.text($("tools-pct"), percentText(pct));
    $("tools-bar").style.width = pct + "%";
    setStep("stage-tools", "tools-state", "running", "Baixando " + percentText(pct));
    toolsState = "running";
  } else if (setupInterrupted) {
    $("tools-meter").hidden = true;
    const failed = setup.state === "failed";
    setStep("stage-tools", "tools-state", setup.state, failed ? "Requer atenção" : "Cancelado");
    toolsState = setup.state;
  } else if (status.tools_ready) {
    $("tools-meter").hidden = true;
    setStep("stage-tools", "tools-state", "done", "Prontas");
    toolsState = "done";
  } else {
    $("tools-meter").hidden = true;
    setStep("stage-tools", "tools-state", "pending", "Pendente");
    toolsState = "pending";
  }
  $("step-tools").dataset.state = toolsState;
  i18n.text($("tools-summary"), toolsState === "done"
      ? "Compilador e bibliotecas prontos."
      : toolsState === "running"
        ? setup.steps.find((step) => step.state === "running")?.name || "Preparando…"
        : "Compilador e bibliotecas, baixados uma única vez.");
  i18n.text($("setup-detail"), setupInterrupted ? setup.detail : "", { translateFields: true });
  $("setup-detail").classList.toggle("error", setup.state === "failed");
  $("setup-start").hidden = setupRunning || toolsState === "done";
  $("setup-start").disabled = busyNow;
  $("setup-cancel").hidden = !setupRunning;

  // 2. Arquivos do jogo
  const folderMode = usingFolder();
  const filesReady = gameFilesReady(status);
  $("tile-base").dataset.ok = String(files.base_ok);
  $("tile-update").dataset.ok = String(files.update_ok);
  $("tile-keys").dataset.ok = String(files.keys_ok);
  i18n.text($("keys-hint"), files.keys_detected
    ? "Encontrado automaticamente: " + files.keys
    : files.keys_ok
      ? "Chaves do seu console"
      : "Encontrado sozinho ao lado do jogo ou em %USERPROFILE%\\.switch");
  if (!folderMode && files.imported)
    setStep("stage-files", "files-state", "done", "Extraídos e verificados");
  else if (filesReady) setStep("stage-files", "files-state", "done", "Prontos");
  else {
    const count = [files.base_ok, files.update_ok, files.keys_ok].filter(Boolean).length;
    const folderState = $("game-folder").value.trim() ? "Confira a pasta" : "Pendente";
    setStep("stage-files", "files-state", "pending", folderMode ? folderState : count + " de 3");
  }
  $("step-files").dataset.state = filesReady ? "done" : "pending";
  const filesSummary = folderMode ? "Pasta do jogo extraído."
    : files.imported ? "Arquivos extraídos e verificados."
    : filesReady ? "Jogo base, atualização e chaves selecionados."
    : "Jogo base, atualização 4.0.1 e chaves do seu console.";
  i18n.text($("files-summary"), filesSummary);
  [...fieldNames, "prepare-dlc-package", "game-folder"].forEach((key) => ($(key).disabled = busyNow));
  $("source-packages").disabled = $("source-folder").disabled = busyNow;
  document.querySelectorAll('#step-files [data-browse]').forEach(button => { button.disabled = busyNow; });
  renderFolderChecks(status);

  // 3. Build
  // (a game built by an earlier launcher version: its runtime lacks this version's fixes until it is rebuilt)
  const dlcUpgrade = status.candidate && dlc.state === "unsupported";
  const stale = (!!status.candidate_stale || dlcUpgrade) && build.state !== "running";
  const done = !stale && !setupRunning && !dlcRunning && (build.state === "candidate" ||
    ((status.candidate || status.installed) && !["running", "failed", "cancelled"].includes(build.state)));
  $("build-stale").hidden = !stale;
  if (stale)
    i18n.text($("build-stale"), dlcUpgrade ? "Atualize a build para usar DLC." :
      status.candidate_version === status.version ? "Atualize a build do jogo para usar os recursos desta edição do launcher." :
      "O jogo deste computador foi preparado por " + (status.candidate_version ? "a versão " + status.candidate_version : "uma versão anterior") +
      " do launcher. Atualize a build para aplicar as correções da versão " + status.version +
      ". A biblioteca do jogo será reaproveitada se for compatível.");
  $("build-idle").hidden = setupRunning || buildRunning || dlcRunning || done;
  $("build-live").hidden = setupRunning || (!buildRunning && !(build.state === "failed" && build.started_ms));
  $("build-done").hidden = !done || buildRunning;
  $("build-actions").hidden = setupRunning || buildRunning || dlcRunning;
  $("go-play").hidden = !done;
  i18n.text($("build"), done ? "Recompilar jogo" : setupInterrupted || build.state === "failed" || build.state === "cancelled"
    ? "Tentar de novo" : stale ? "Atualizar a build" : "Preparar jogo");
  $("build").classList.toggle("primary", !done);
  $("build").classList.toggle("ghost", done);
  $("build").disabled = busyNow;
  $("build").dataset.busy = String(busyNow);
  $("cancel").disabled = !buildRunning;
  $("cancel").hidden = !buildRunning;
  if (buildRunning || build.state === "failed") {
    const pct = build.percent || 0;
    i18n.text($("build-phase"), build.state === "failed" ? "A build parou" : build.phase || "Iniciando");
    i18n.text($("build-sub"), build.state === "failed" ? "Veja o motivo abaixo; ao tentar de novo, o que já foi feito é reaproveitado." : "Etapa atual");
    i18n.text($("build-pct"), percentText(pct));
    $("build-bar").style.width = pct + "%";
    $("build-live").classList.toggle("failed", build.state === "failed");
    if (buildRunning) {
      const left = remaining(build);
      i18n.text($("build-eta"), left === null ? "calculando…" : minutes(left));
      i18n.text($("build-finish"), left === null ? "—" : new Date(Date.now() + left * 1000).toLocaleTimeString(i18n.language, { hour: "2-digit", minute: "2-digit" }));
      tick();
    } else {
      i18n.text($("build-eta"), "—");
      i18n.text($("build-finish"), "—");
      if (build.duration_s) i18n.text($("build-elapsed"), clock(build.duration_s));
    }
    if (build.state === "failed") $("build-idle").hidden = false;
  }
  i18n.text($("build-took"), build.duration_s && build.state === "candidate"
    ? "Concluída em " + clock(build.duration_s) + "."
    : "Build do jogo pronta para jogar.");
  i18n.text($("build-detail"), dlcRunning || status.dlc_import?.state === "failed" ? status.dlc_import.detail
    : !setupRunning && (build.state === "failed" || build.state === "cancelled") ? build.detail : "", { translateFields: true });
  $("build-detail").classList.toggle("error", build.state === "failed");
  let buildStep = "pending";
  if (dlcRunning) {
    setStep("stage-build", "prepare-state", "running", "Importando DLC…");
    buildStep = "running";
  } else if (buildRunning) {
    setStep("stage-build", "prepare-state", "running", percentText(build.percent || 0));
    buildStep = "running";
  } else if (build.state === "failed") {
    setStep("stage-build", "prepare-state", "failed", "Requer atenção");
    buildStep = "failed";
  } else if (build.state === "cancelled") setStep("stage-build", "prepare-state", "pending", "Cancelada");
  else if (stale) setStep("stage-build", "prepare-state", "pending", "Atualizar");
  else if (done) {
    setStep("stage-build", "prepare-state", "done", "Pronta");
    buildStep = "done";
  } else setStep("stage-build", "prepare-state", "pending", "Pendente");
  $("step-build").dataset.state = buildStep;
  i18n.text($("build-summary"), buildRunning
    ? (build.phase || "Em andamento")
    : done
      ? "Jogo pronto."
      : "Traduz e compila o jogo para o seu PC.");
  if (buildRunning) i18n.append($("build-summary"), " · " + percentText(build.percent || 0));

  // The step to act on is open; finished ones close unless the user opened them.
  const current = buildRunning ? "step-build" : toolsState !== "done" ? "step-tools"
    : build.state === "failed" || done || stale ? "step-build"
      : !filesReady ? "step-files" : "step-build";
  const open = new Set([current, ...userOpened]);
  if (toolsState !== "done" && !filesReady) open.add("step-files"); // (files can be chosen while tools download)
  steps.forEach((id) => openStep(id, open.has(id)));

  window.dispatchEvent(new CustomEvent("installationstatus", {detail: status}));
}

/* ---------- Multijogador (Steam) ---------- */
let roomMenu = 0;
let previousSession = null;
let lastSteamError = null;
let steamData = null;
let onlineService = "steam";
function chooseOnline(service) {
  if (service === "nextendo" && $("online-nextendo").disabled) return;
  onlineService = service;
  for (const name of ["infinity", "nextendo", "steam"]) {
    const selected = name === service;
    $(`online-${name}`).setAttribute("aria-pressed", String(selected));
    $(`online-${name}-panel`).hidden = !selected;
  }
  if (service === "steam") loadSteam();
  else if (service === "nextendo") loadNextendo();
  else loadInfinity();
}
$("online-infinity").onclick = () => chooseOnline("infinity");
$("online-nextendo").onclick = () => chooseOnline("nextendo");
$("online-steam").onclick = () => chooseOnline("steam");
window.addEventListener("launchertabchange", ({detail}) => {
  if (detail === "session") chooseOnline(onlineService);
  else if (detail === "play") loadInfinity();
});

let infinityLoading = false;
let infinityStage = "idle";
let infinityShown = "";
let infinityInfo = null;
let infinityPending = false;
let infinityReturn = false; // a sign-in ended: on to the Play page once its server is known
const infinityOpen = () => !$("session").hidden && onlineService === "infinity";
// The game starts once a seat is there, whichever page is open meanwhile.
async function loadInfinity() {
  if (infinityLoading || !infinityOpen() && $("play").hidden && !infinityInfo?.play) return;
  infinityLoading = true;
  try {
    renderInfinity(await api(infinityOpen() ? "infinity/state" : "infinity/brief"));
  } catch (_) {
    i18n.text($("infinity-profile"), "Não foi possível consultar o Infinity.");
  } finally {
    infinityLoading = false;
  }
}
function renderInfinity(info) {
  const signingIn = info.stage !== "idle";
  const naming = info.stage === "choose" || info.stage === "finishing";
  const inBrowser = info.stage === "waiting" || info.stage === "confirming";
  const native = $("community-links").dataset.native === "true";
  if (info.stage === "choose" && infinityStage !== "choose") $("infinity-name").value = info.suggested;
  if (infinityStage !== "idle" && info.stage === "idle") infinityReturn = !!info.name && !info.error;
  infinityStage = info.stage;
  const started = info.game && !infinityInfo?.game;
  infinityInfo = info;
  renderPlayServer();
  renderStartButton();
  if (started && !gamePid) refresh().catch(() => {});
  if (infinityReturn && info.refusal) infinityReturn = false;
  if (infinityReturn && info.verified && info.listed) {
    infinityReturn = false;
    if (info.selected && infinityOpen()) {
      notice("");
      showTab("play");
    }
  }
  $("infinity-name-form").hidden = !naming;
  $("infinity-name").disabled = $("infinity-create").disabled = info.stage !== "choose";
  $("infinity-login").hidden = signingIn || !info.can_sign_in;
  $("infinity-reopen").hidden = !inBrowser || !native;
  $("infinity-page").hidden = !inBrowser || native;
  if (inBrowser) $("infinity-page").href = info.url;
  else $("infinity-page").removeAttribute("href");
  $("infinity-cancel").hidden = !signingIn;
  $("infinity-logout").hidden = signingIn || !info.name;
  i18n.text($("infinity-profile"),
    info.stage === "waiting" ? `Conclua o login no navegador. Código: ${info.code}`
    : info.stage === "confirming" ? `Confirme no navegador que o código é ${info.code}.`
    : info.stage === "choose" ? "Discord confirmado. Falta o nome que os outros jogadores vão ver."
    : signingIn ? "Conectando ao Infinity…"
    : !info.name ? "Você não entrou no Infinity."
    : info.verified ? `Jogando como: ${info.name}`
    : info.refusal ? `Conta: ${info.name}` : `Verificando a conta ${info.name}…`);
  const problem = info.error || (signingIn ? "" : info.refusal) || "";
  i18n.text($("infinity-error"), problem);
  $("infinity-error").hidden = !problem;
  const servers = info.servers ?? [];
  i18n.text($("infinity-count"), !info.listed ? "Procurando servidores…"
    : !info.servers ? "Não foi possível consultar os servidores."
    : servers.length ? "" : "Nenhum servidor no ar agora.");
  const play = info.play;
  i18n.text($("infinity-play"), play ? (play.position ? `Na fila de ${play.name}: posição ${play.position}`
    : `Entrando em ${play.name}…`) : info.game ? "Jogo em execução" : "");
  i18n.text($("infinity-play-error"), info.play_error || "");
  $("infinity-play-error").hidden = !info.play_error;
  // Drawn again only when something changed: a button keeps its focus.
  const shown = JSON.stringify([servers, play?.endpoint, info.game, info.verified, info.selected, info.connected, signingIn, document.documentElement.lang]);
  if (shown === infinityShown) return;
  infinityShown = shown;
  const row = server => {
    const occupancy = document.createElement("span");
    occupancy.textContent = `${server.players}/${server.capacity}`;
    if (play?.endpoint === server.endpoint)
      return listItem(server.name, [occupancy, steamButton("Cancelar", () => infinityCommand("leave"))]);
    const connected = info.connected === server.endpoint;
    if (connected || !info.connected && info.selected === server.endpoint) {
      const mark = document.createElement("strong");
      i18n.text(mark, connected ? "Conectado" : "Servidor selecionado");
      const row = listItem(server.name, [occupancy, mark]);
      row.setAttribute("aria-current", "true");
      return row;
    }
    const button = steamButton("Usar este servidor", async () => {
      await infinityCommand("server", { endpoint: server.endpoint });
      showTab("play");
      return viewOnly;
    }, true);
    button.disabled = !!play || info.game || !info.verified || signingIn;
    return listItem(server.name, [occupancy, button]);
  };
  const official = servers.filter(server => server.official), community = servers.filter(server => !server.official);
  $("infinity-official").hidden = !servers.length;
  $("infinity-official-none").hidden = official.length > 0;
  $("infinity-official-servers").replaceChildren(...official.map(row));
  $("infinity-community").hidden = !community.length;
  i18n.text($("infinity-community-title"), `Servidores da comunidade (${community.length})`);
  $("infinity-community-servers").replaceChildren(...community.map(row));
}
// Which server "Play on Infinity" uses, with that button, under Start game. Nothing without an account: Online has the sign-in.
function renderPlayServer() {
  const info = infinityInfo;
  const offline = !canStartGame && !gamePid || ctgpOffline || nextendoSupported || steamSession;
  // A line being waited in stays in view: its button leaves it.
  $("play-server").hidden = !info?.play && (!info?.name || offline || !!info.game);
  $("play-server-error").hidden = !info?.play_error || offline;
  if (!info) return;
  i18n.text($("play-server-error"), info.play_error || "");
  const server = info.servers?.find(server => server.endpoint === info.selected);
  i18n.text($("play-server-name"), info.play
    ? (info.play.position ? `Na fila de ${info.play.name}: posição ${info.play.position}` : `Entrando em ${info.play.name}…`)
    : server ? `Servidor: ${server.name} (${server.players}/${server.capacity})`
    : info.refusal && !info.verified ? `Conta: ${info.name}`
    : info.verified && info.listed ? "Nenhum servidor selecionado." : "Procurando servidores…");
  $("play-server-change").hidden = !!info.play;
}
function openInfinity() {
  onlineService = "infinity";
  showTab("session");
  return viewOnly;
}
$("play-server-change").onclick = openInfinity;
// Starts the game on the selected server, or opens what is missing: the sign-in, or the choice of a server.
async function playInfinity() {
  let info;
  for (let tries = 0; tries < 60; tries++) {
    info = await api("infinity/state");
    if (!info.name || info.stage !== "idle" || info.refusal && !info.verified || info.verified && info.listed) break;
    await new Promise(done => setTimeout(done, 300)); // just opened: the account and the servers are being asked for
  }
  renderInfinity(info);
  if (!info.name || !info.verified) {
    if (!info.name) notice("Entre com o Discord para jogar no Infinity.");
    return openInfinity();
  }
  if (!info.selected) {
    notice("Escolha um servidor para jogar online.");
    return openInfinity();
  }
  return withPilot("play", () => infinityCommand("play", { endpoint: info.selected }));
}
async function infinityCommand(command, body = {}) {
  await api(`infinity/${command}`, body);
  await loadInfinity();
  return viewOnly;
}
for (const command of ["login", "reopen", "cancel", "logout"])
  $(`infinity-${command}`).onclick = () => action(() => infinityCommand(command));
$("infinity-name-form").onsubmit = event => {
  event.preventDefault();
  action(() => infinityCommand("name", { name: $("infinity-name").value }));
};

let nextendoLoading = false;
async function loadNextendo() {
  if ($("session").hidden || onlineService !== "nextendo" || nextendoLoading) return;
  nextendoLoading = true;
  try {
    const info = await api("nextendo/state");
    const {supported, signed_in: signedIn, signing_in: signingIn, can_change: canChange} = info;
    $("nextendo-login").hidden = signedIn || signingIn;
    $("nextendo-register").hidden = signedIn || signingIn;
    $("nextendo-login").disabled = !supported || !canChange;
    $("nextendo-logout").hidden = !signedIn && !signingIn;
    $("nextendo-logout").disabled = !canChange;
    i18n.text($("nextendo-logout"), signingIn ? "Cancelar login" : "Sair do Nextendo");
    const profile = $("nextendo-profile");
    if (signingIn) i18n.text(profile, "Conclua o login no navegador.");
    else if (signedIn && info.username) i18n.text(profile, `Jogando como: ${info.username}`);
    else i18n.text(profile, signedIn ? "Conta conectada. Nome indisponível."
      : info.login_failed ? "O login não foi concluído. Tente novamente."
      : supported ? "Você não entrou no Nextendo." : "Prepare ou atualize a build para entrar no Nextendo.");
    const count = $("nextendo-count");
    if (signedIn && Number.isInteger(info.players)) {
      i18n.text(count, info.stale ? `${info.players} jogadores na última atualização.` : `${info.players} jogadores online`);
    } else i18n.text(count, signedIn ? "Dados das salas indisponíveis." : "Entre no Nextendo para ver jogadores e salas.");
    if (signedIn && Array.isArray(info.rooms)) {
      $("nextendo-rooms").replaceChildren(...info.rooms.map(room => {
        const occupancy = document.createElement("span");
        occupancy.textContent = `${room.players}/${room.capacity}`;
        return listItem(room.mode || i18n.t("Modo não informado"), [occupancy]);
      }));
    } else $("nextendo-rooms").replaceChildren();
  } catch (_) {
    i18n.text($("nextendo-profile"), "Não foi possível consultar o Nextendo.");
  } finally {
    nextendoLoading = false;
  }
  loadNextendoPing().catch(() => {});
}
// (#283) TCP connect time to Nextendo's game server and account service, measured by the launcher.
async function loadNextendoPing() {
  if ($("online-nextendo").disabled) return;
  const ping = await api("nextendo/ping");
  const line = $("nextendo-ping");
  line.dataset.quality = !ping.measured ? "" : ping.game_ms == null ? "down" : ping.game_ms < 80 ? "good" : ping.game_ms < 150 ? "fair" : "poor";
  if (!ping.measured) i18n.text(line, "Medindo o ping do Nextendo…");
  else if (ping.game_ms == null) i18n.text(line, "O servidor de jogo do Nextendo não respondeu.");
  else if (ping.account_ms == null) i18n.text(line, `Ping do servidor de jogo: ${ping.game_ms} ms`);
  else i18n.text(line, `Ping do servidor de jogo: ${ping.game_ms} ms · contas: ${ping.account_ms} ms`);
  if (!ping.measured || ping.running) setTimeout(() => loadNextendoPing().catch(() => {}), 1500);
}
async function changeNextendoAccount(command) {
  await api(`nextendo/${command}`, {});
  await loadNextendo();
  return viewOnly;
}
$("nextendo-login").onclick = () => action(() => nextendoTrusted
  ? changeNextendoAccount("login") : confirmNextendo(() => changeNextendoAccount("login")));
$("nextendo-logout").onclick = () => action(() => changeNextendoAccount("logout"));
$("nextendo-forget").onclick = () => action(async () => {
  if (!confirm(i18n.t("Remover o login salvo do Nextendo deste perfil?"))) return viewOnly;
  await api("nextendo/logout", {});
  return { message: "Login salvo do Nextendo removido." };
});
function listItem(text, buttons) {
  const row = document.createElement("li");
  const label = document.createElement("span");
  label.textContent = text;
  row.append(label, ...buttons);
  return row;
}
function steamButton(text, fn, primary = false) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = primary ? "primary" : "ghost";
  i18n.text(button, text);
  button.onclick = () => action(fn);
  return button;
}
function steamJoinButtons(lobby, manualLabel = "Entrar") {
  if (!previousSession?.directJoin) return [steamButton(manualLabel, () => joinSteam(lobby), true)];
  return [
    steamButton("Entrar (1P)", () => joinSteam(lobby, 1), true),
    steamButton("Entrar (2P)", () => joinSteam(lobby, 2)),
  ];
}
function renderSteam() {
  const data = steamData;
  const hosting = !!data?.room && !!previousSession?.hosting;
  $("steam-invites").replaceChildren(...(data?.invites ?? []).map((invite) =>
    listItem(i18n.t("Convite de {0}").replace("{0}", invite.friend), [
      ...steamJoinButtons(invite.lobby, "Aceitar"),
      steamButton("Recusar", () => api("steam/dismiss", { lobby: invite.lobby })),
    ])));
  const rooms = [...new Map((data?.friends ?? [])
    .filter(friend => friend.room && friend.room !== data.room)
    .map(friend => [friend.room, friend])).values()];
  $("steam-rooms").replaceChildren(...rooms.map((friend) =>
    listItem(i18n.t("Sala de {0}").replace("{0}", friend.name), steamJoinButtons(friend.room))));
  $("steam-empty").hidden = !data || !!(data.invites?.length || rooms.length);
  const filter = $("friend-filter").value.trim().toLowerCase();
  const friends = (data?.friends ?? []).filter((friend) => friend.name.toLowerCase().includes(filter));
  $("steam-friends").replaceChildren(...friends.map((friend) => {
    const row = listItem(friend.name, hosting ? [steamButton("Convidar", () => api("steam/invite", { friend: friend.id }))] : []);
    const presence = document.createElement("small");
    presence.className = "mp-presence";
    i18n.text(presence, { online: "Online", busy: "Ocupado", away: "Ausente", offline: "Offline" }[friend.presence]
      || (friend.online ? "Online" : "Offline"));
    row.querySelector("span").append(presence);
    return row;
  }));
  if (!friends.length) {
    const empty = document.createElement("li");
    i18n.text(empty, data ? (filter ? "Nenhum amigo encontrado nesta busca." : "Nenhum amigo disponível na lista da Steam.") : "Abra a Steam para ver seus amigos.");
    $("steam-friends").replaceChildren(empty);
  }
}
let steamLoading = false;
async function loadSteam() {
  if ($("session").hidden || onlineService !== "steam" || steamLoading) return;
  steamLoading = true;
  try {
    steamData = await api("steam/friends");
    i18n.text($("steam-state"), "Steam em execução.");
    $("steam-detail").hidden = true;
  } catch (error) {
    steamData = null;
    i18n.text($("steam-state"), "Steam desconectada.");
    i18n.text($("steam-detail"), error.message);
    $("steam-detail").hidden = false;
  } finally {
    steamLoading = false;
  }
  renderSteam();
}
const hostSteam = automatic => action(() => withPilot("session", () => api("steam/host", { automatic })));
$("steam-host").onclick = () => hostSteam(true);
$("steam-host-manual").onclick = () => hostSteam(false);
i18n.text($("steam-navigation").options[0], "Entrar automaticamente no jogo");
i18n.text($("steam-navigation").options[1], "Navegar manualmente no jogo");
$("steam-navigation").onchange = () => action(() => api("steam/navigation", {
  automatic: $("steam-navigation").value === "automatic",
}));
$("steam-overlay").onclick = () => action(() => api("session/steam-overlay-invite", {}));
$("friend-filter").oninput = renderSteam;
$("leave").onclick = () => action(() => api("session/stop", {}));
setInterval(loadSteam, 5000);
setInterval(loadNextendo, 2000);
setInterval(loadInfinity, 2000);

/* ---------- Jogar e suporte ---------- */
const playSolo = () => api("play", { online: false });
async function playAuto(options = {}) {
  const result = await api("play", { startup: "auto", ...options });
  if (!result.nextendo_mod_prompt) return result;
  $("nextendo-mods-remember").checked = false;
  $("nextendo-mods-update").hidden = result.can_load_mods;
  $("nextendo-mods-load").disabled = !result.can_load_mods;
  $("nextendo-mods-dialog").showModal();
  return viewOnly;
}
const playOffline = () => api("play", { startup: "offline" });
const optionsPanel = $("play-options-panel");
const optionsToggle = $("play-options");
const playSplit = optionsPanel.parentElement;
function showPlayOptions(open) {
  optionsPanel.hidden = !open;
  optionsToggle.setAttribute("aria-expanded", String(open));
}
optionsToggle.onclick = () => {
  showPlayOptions(optionsPanel.hidden);
  if (!optionsPanel.hidden) $("play-offline").focus();
};
document.addEventListener("click", event => {
  if (!event.target.closest(".play-split")) showPlayOptions(false);
});
playSplit.addEventListener("focusout", event => {
  if (event.relatedTarget && !playSplit.contains(event.relatedTarget)) showPlayOptions(false);
});
playSplit.addEventListener("keydown", event => {
  if (event.key === "Escape" && !optionsPanel.hidden) {
    showPlayOptions(false);
    optionsToggle.focus();
  }
});
window.addEventListener("launchertabchange", () => showPlayOptions(false));
let gamePid = null;
let launchPending = "";
let stopRequested = null;
let canStartGame = false;
let steamSession = false;

function renderStartButton() {
  const stopping = stopRequested?.pid === gamePid && stopRequested.until > Date.now();
  // While a seat on an Infinity server is being taken, that game is the one that starts.
  const entering = !gamePid && (infinityPending || !!infinityInfo?.play);
  const text = launchPending || (stopping ? "Encerrando jogo…" : gamePid ? "Parar jogo" : "Iniciar jogo");
  const start = $("play-main");
  i18n.text(start, text);
  start.disabled = savingMod || !!launchPending || stopping || entering || (!gamePid && (!canStartGame || modsImporting));
  playSplit.dataset.running = String(!!gamePid);
  playSplit.setAttribute("aria-busy", String(!!launchPending || stopping));
  const optionsDisabled = savingMod || modsImporting || !canStartGame || !!gamePid || !!launchPending || !!entering;
  optionsToggle.hidden = !!gamePid;
  optionsToggle.disabled = $("play-offline").disabled = optionsDisabled;
  if (optionsDisabled) showPlayOptions(false);
  renderInfinityButton();
  updateSettingsLock();
}
// "Play on Infinity", under Start game: its own button, so Start game never needs an account or a server.
function renderInfinityButton() {
  const button = $("play-infinity");
  const entering = !gamePid && infinityInfo?.play;
  const inLine = entering && entering.position > 0;
  i18n.text(button, infinityPending || entering && !inLine ? "Iniciando jogo…" : inLine ? "Sair da fila" : "Jogar no Infinity");
  button.disabled = infinityPending || (entering && !inLine)
    || (!entering && (savingMod || modsImporting || !canStartGame || !!launchPending));
  button.setAttribute("aria-busy", String(infinityPending || !!entering && !inLine));
}
$("play-infinity").onclick = async () => {
  showPlayOptions(false);
  if (infinityInfo?.play) return action(() => infinityCommand("leave"));
  if (busy || launchPending || infinityPending) return;
  infinityPending = true;
  renderStartButton();
  try { await action(playInfinity); }
  finally {
    infinityPending = false;
    renderStartButton();
  }
};

async function playAction(label, fn) {
  if (busy || launchPending) return;
  launchPending = label;
  renderStartButton();
  try { await action(fn); }
  finally {
    launchPending = "";
    renderStartButton();
  }
}

$("play-main").onclick = () => {
  showPlayOptions(false);
  if (gamePid) {
    const pid = gamePid;
    return playAction("Encerrando jogo…", async () => {
      await api("game/stop", { pid });
      stopRequested = { pid, until: Date.now() + 5000 };
    });
  }
  return playAction("Iniciando jogo…", () => withPilot("play", () => {
    if (!ctgpOffline && nextendoSupported && !nextendoTrusted) return confirmNextendo(startAutoWithFeedback);
    return playAuto();
  }));
};
$("play-offline").onclick = () => {
  showPlayOptions(false);
  return playAction("Iniciando jogo…", () => withPilot("play", playOffline));
};
async function startAutoWithFeedback(options) {
  launchPending = "Iniciando jogo…";
  renderStartButton();
  try {
    const result = await playAuto(options);
    if (result !== viewOnly) await refresh();
    return result;
  } finally {
    launchPending = "";
    renderStartButton();
  }
}
$("nextendo-mods-cancel").onclick = () => $("nextendo-mods-dialog").close();
for (const [button, load] of [["nextendo-mods-load", true], ["nextendo-mods-skip", false]]) {
  $(button).onclick = () => {
    $("nextendo-mods-dialog").close();
    return playAction("Iniciando jogo…", () => playAuto({
      load_romfs_mods: load, remember_mods: $("nextendo-mods-remember").checked,
    }));
  };
}
$("play-online").onclick = () => action(() => withPilot("session", () => api("play", { online: true })));
let nextendoSupported = false;
let nextendoTrusted = false;
let ctgpOffline = false;
let nextendoAfterConsent;
function confirmNextendo(start) {
  nextendoAfterConsent = start;
  $("nextendo-consent").showModal();
  return viewOnly;
}
$("nextendo-cancel").onclick = () => $("nextendo-consent").close();
$("community-links").onclick = $("support-credits").onclick = $("infinity-links").onclick = event => {
  const link = event.target.closest("a");
  if (!link || (!window.__TAURI_INTERNALS__ && $("community-links").dataset.native !== "true")) return;
  event.preventDefault();
  api("community/link", { url: link.href }).catch(error => notice(error.message, true));
};
$("nextendo-account-links").onclick = event => {
  const link = event.target.closest("a");
  if (!link || $("nextendo-account-links").dataset.native !== "true") return;
  event.preventDefault();
  action(() => api("nextendo/account", { register: link.pathname === "/register" }));
};
$("nextendo-accept").onclick = () => action(async () => {
  const key = $("nextendo-key").textContent;
  $("nextendo-consent").close();
  await api("nextendo/trust", { key });
  nextendoTrusted = true;
  return nextendoAfterConsent();
});
let lastReport = null, lastRefusal = null, lastFallback = false;
let update = null;
function renderUpdate(result) {
  update = result;
  i18n.text($("update-state"), result.message);
  $("update-install").disabled = !(result.available && result.installable);
  $("update-portable").disabled = !(result.available && result.portable_zip && !result.managed);
  $("update-chip").hidden = !result.available;
  if (result.available && result.managed)
    i18n.append($("update-state"), " O RecompLauncher gerencia esta instalação: atualize por ele.");
  else if (result.available && !result.installable && !result.portable_zip)
    i18n.append($("update-state"), " Esta é uma edição de desenvolvimento: atualize pelo git.");
}
$("update-check").onclick = () =>
  action(async () => {
    const result = await api("update/check", {});
    renderUpdate(result);
    return result;
  });
$("update-install").onclick = () =>
  action(async () => {
    if (!update?.available) return { message: "Verifique as atualizações primeiro." };
    if (!confirm(i18n.t(`Instalar ${update.latest.tag} agora? O Launcher será fechado e reaberto.`)))
      return { message: "Atualização adiada." };
    return api("update/install", {});
  });
$("update-portable").onclick = () =>
  action(async () => {
    const result = await api("update/portable", {});
    $("portable-update-path").textContent = result.path;
    $("portable-update-saved").hidden = false;
    return result;
  });
$("open-reports").onclick = () => action(() => api("open", { what: "reports" }));
for (const folder of ["data", "saves", "save-backups", "mods"]) {
  $("open-" + folder).onclick = () => action(() => api("open", { what: folder }));
}
$("open-portable").onclick = () => action(() => api("open", { what: "portable" }));
$("open-updates").onclick = () => action(() => api("open", { what: "updates" }));
$("save-import-form").onsubmit = event => {
  event.preventDefault();
  action(async () => {
    const source = $("save-import-source").value.trim();
    const choice = $("save-import-target");
    const target = choice.value;
    if (!source || !target) return viewOnly;
    if (!confirm(i18n.t(`Importar o save para ${choice.selectedOptions[0].textContent}? Se já houver um save, o launcher fará um backup antes de substituí-lo.`))) return viewOnly;
    const result = await api("save/import", { source, target });
    $("save-import-backup").textContent = result.backup ?? "";
    $("save-import-backed-up").hidden = !result.backup;
    return result;
  });
};

let bannerRequest;
let bannerReady;
let bannerToolsReady;
let bannerRevealed = false;
const playBanner = $("play-banner");
playBanner.addEventListener("animationend", () => playBanner.classList.remove("revealing"));

function revealPlayBanner() {
  if (bannerRevealed || $("play").hidden || $("play-top").dataset.art !== "ready") return;
  bannerRevealed = true;
  playBanner.classList.add("revealing");
}

function showPlayArt(state) {
  $("play-top").dataset.art = state;
  playBanner.setAttribute("aria-busy", String(state === "loading"));
  playBanner.setAttribute("aria-hidden", String(state !== "ready"));
  if (state === "ready") revealPlayBanner();
  else playBanner.classList.remove("revealing");
}
async function updatePlayBanner(ready = bannerReady, toolsReady = bannerToolsReady) {
  const art = $("play-top");
  if (ready !== bannerReady || (ready && toolsReady && !bannerToolsReady && art.dataset.art !== "ready")) {
    bannerRequest?.abort();
    bannerRequest = undefined;
    showPlayArt("loading");
  }
  bannerReady = ready;
  bannerToolsReady = toolsReady;
  if ($("play").hidden || bannerRequest || art.dataset.art !== "loading") return;
  const controller = new AbortController();
  bannerRequest = controller;
  // Cached art and missing art can both resolve before the first Play paint.
  const loading = new Promise(resolve => setTimeout(resolve, 250));
  async function settle(state) {
    await loading;
    if (!controller.signal.aborted) showPlayArt(state);
  }
  try {
    const response = await fetch("/api/play/art", { headers: { "X-MK8-Token": token }, signal: controller.signal });
    if (controller.signal.aborted) return;
    if (response.status === 202) return;
    if (!response.ok) { await settle("empty"); return; }
    const image = await response.blob();
    if (controller.signal.aborted) return;
    const img = $("play-banner-image");
    const previous = img.getAttribute("src");
    img.src = URL.createObjectURL(image);
    if (previous) URL.revokeObjectURL(previous);
    await img.decode();
    await settle("ready");
  } catch {
    await settle("empty");
  } finally {
    if (bannerRequest === controller) bannerRequest = undefined;
  }
}

let previousGameLog, previousBuildState;
const logStates = new Map();
let refreshPending;
function refresh() {
  // Queue changes made during a poll. Periodic polls can simply skip a busy cycle.
  const run = (refreshPending || Promise.resolve()).then(refreshStatus, refreshStatus);
  refreshPending = run;
  const clear = () => { if (refreshPending === run) refreshPending = null; };
  run.then(clear, clear);
  return run;
}
async function refreshStatus() {
  const status = await api("status");
  ctgpOffline = !!status.ctgp?.enabled;
  const resetModChoice = $("nextendo-mods-reset");
  if (resetModChoice) resetModChoice.hidden = !status.nextendo_available;
  if (resetModChoice) resetModChoice.disabled = !status.nextendo_mod_choice_saved;
  const nextGamePid = status.game_pid || null;
  if (gamePid && gamePid !== nextGamePid) settingsSyncPending = true;
  gamePid = nextGamePid;
  // Windows installs the verified AMD/NVIDIA components (Graphics); Linux builds them on the FSR page.
  const platformChanged = window.mk8Platform !== status.platform;
  window.mk8Platform = status.platform;
  if (platformChanged) updateGraphics();
  const fsrTab = document.querySelector('[data-tab="fsr"]');
  if (fsrTab) fsrTab.hidden = status.platform !== "linux";
  if (status.steam_join_after_mii && !busy) {
    const lobby = await api("steam/claim-join", {});
    if (lobby) void action(() => joinSteam(lobby));
  }
  const dlcBusy = status.dlc_import?.state === "running" || status.ctgp_import?.state === "running";
  if (status.room_menu !== roomMenu) {
    roomMenu = status.room_menu;
    onlineService = "steam";
    showTab("session");
  }
  const running = status.build.state === "running";
  updateModImport(status.mod_import);
  const diagnosing = !!status.mod_diagnosing;
  showModCrash(status.mod_crash_notice);
  const nextModsLocked = running || status.setup?.state === "running" || dlcBusy || diagnosing
    || modsImporting || !!status.game_pid || status.session.hosting || status.session.connected || status.session.steam_active;
  const nextModsCrash = Boolean(status.mods_crash);
  $("review-crashed-mods").hidden = !nextModsCrash || diagnosing || !!status.game_pid;
  if ((modsLocked && !nextModsLocked || modsCrash !== nextModsCrash)
      && !$("play").hidden && !$("play-content-panel").hidden && !$("play-mods").hidden)
    refreshRomfsMods();
  modsCrash = nextModsCrash;
  modsLocked = nextModsLocked;
  modsList.disabled = modsLocked || savingMod;
  $("save-import-fields").disabled = running || status.setup?.state === "running" || dlcBusy
    || !!status.game_pid || status.session.hosting || status.session.connected || status.session.steam_active;
  i18n.text($("version"), "v" + status.version);
  $("open-reports").hidden = !status.windowed;
  for (const folder of ["data", "saves", "save-backups", "mods"]) {
    $("open-" + folder).hidden = !status.windowed;
  }
  const portable = status.portable;
  $("portable-storage").hidden = !portable;
  $("portable-dir").textContent = portable?.folder ?? "";
  $("open-portable").hidden = !(portable && status.windowed);
  $("portable-external-data").hidden = !portable?.external_data;
  $("update-install").hidden = Boolean(portable?.zip_updates);
  $("update-portable").hidden = !portable?.zip_updates;
  $("update-help").hidden = Boolean(portable?.zip_updates);
  $("portable-update-help").hidden = !portable?.zip_updates;
  $("open-updates").hidden = !(status.windowed && $("portable-update-path").textContent);
  const refusal = status.nextendo_refusal_message;
  const fellBack = !!status.nextendo_fell_back;
  if (fellBack && !lastFallback) notice("O Nextendo não respondeu a tempo. Iniciando o jogo offline.");
  lastFallback = fellBack;
  if (refusal && refusal !== lastRefusal && lastReport !== null) notice(refusal, true);
  lastRefusal = refusal;
  if (status.last_report && status.last_report !== lastReport) {
    if (lastReport !== null && !refusal && !fellBack) notice("O jogo fechou com erro. Um relatório foi salvo em Suporte.", true);
    lastReport = status.last_report;
    $("report-path").textContent = status.last_report;
  } else if (lastReport === null) lastReport = "";
  renderInstall(status);
  if (!$("play").hidden && !$("play-content-panel").hidden && !$("dlc-card").hidden && !$("dlc-files").hidden) await refreshDlcFiles();
  if (settingsSyncPending || !$("settings").hidden || !$("play").hidden) await loadGameSettings();
  const playReady = Boolean(status.installed || status.candidate);
  const gameText = diagnosing ? "Verificando quais mods RomFS causaram a falha…"
    : status.game_pid ? "Jogo em execução"
    : status.game_exit && status.game_exit !== "exit code: 0" && status.game_exit !== "exit status: 0"
      ? refusal || "Processo encerrado: " + status.game_exit : "";
  $("game-state").hidden = !gameText;
  // (#326) A GPU without Vulkan 1.3 cannot run the game: say so before the long preparation, not after it.
  const gpu = status.gpu_check;
  const gpuText = !gpu || gpu.ok ? ""
    : gpu.gpu ? i18n.t("Sua placa de vídeo ({0}) oferece Vulkan {1}, e o jogo precisa de Vulkan 1.3. Atualize o driver pelo site do fabricante antes de preparar o jogo. Placas mais antigas, como GeForce GTX 600/700 e Radeon HD 7000/R7/R9 200 no Windows, não rodam o jogo.")
        .replace("{0}", gpu.gpu).replace("{1}", gpu.vulkan)
    : i18n.t("Nenhum driver Vulkan foi encontrado. Instale o driver da placa de vídeo pelo site da AMD, NVIDIA ou Intel antes de preparar o jogo.");
  for (const id of ["gpu-requirement", "play-gpu-requirement"]) {
    $(id).hidden = !gpuText;
    if ($(id).textContent !== gpuText) $(id).textContent = gpuText;
  }
  i18n.text($("game-state"), gameText);
  $("play-prepare").hidden = playReady || running || status.setup.state === "running";
  updatePlayBanner(playReady, status.tools_ready);
  const miiJobs = Object.values(status.mii_preparation || {});
  const miiBusy = miiJobs.some(job => job.state === "running");
  const miiFailure = miiJobs.find(job => job.state === "failed");
  const miiText = miiBusy ? "Preparando os modelos Mii. Jogar será liberado ao concluir."
    : miiFailure?.detail || "";
  $("mii-preparation-state").hidden = !miiText;
  i18n.text($("mii-preparation-state"), miiText);
  if (!miiBusy && $("notice").dataset.message === "Aguarde a conversão Mii terminar.") {
    const completed = miiJobs.some(job => job.state === "done");
    notice(miiText || (completed ? "Modelos Mii prontos. Você já pode jogar." : ""), !!miiFailure);
  }
  canStartGame = playReady && !running && status.setup.state !== "running" && !miiBusy && !dlcBusy && !diagnosing;
  if (stopRequested?.pid !== gamePid) stopRequested = null;
  steamSession = status.session.hosting || status.session.connected || status.session.steam_active;
  renderStartButton();
  $("play-online").hidden = !status.session.connected;
  $("play-online").disabled = !canStartGame || !!gamePid || !status.session.connected;
  const available = status.nextendo_available === true;
  $("online-nextendo").disabled = !available;
  $("nextendo-unavailable").hidden = available;
  $("nextendo-forget").hidden = available;
  $("nextendo-forget").disabled = !!gamePid || running || status.setup.state === "running" || dlcBusy || miiBusy;
  if (!available && onlineService === "nextendo") chooseOnline("steam");
  nextendoSupported = available && Boolean(status.nextendo_supported);
  nextendoTrusted = Boolean(status.nextendo_trusted);
  renderPlayServer();
  $("community-links").dataset.native = String(status.windowed);
  $("nextendo-account-links").dataset.native = String(status.windowed);
  $("nextendo-key").textContent = status.nextendo_game_key;
  $("nextendo-rebuild").hidden = !(status.candidate || status.installed) || status.nextendo_supported;
  const session = status.session;
  const active = session.hosting || session.slot !== null;
  for (const id of ["steam-host", "steam-host-manual"]) {
    $(id).hidden = active;
    $(id).disabled = ctgpOffline || !!status.game_pid || running || status.setup.state === "running" || miiBusy || dlcBusy;
  }
  if (!busy && document.activeElement !== $("steam-navigation")) {
    $("steam-navigation").value = session.steam_auto_join === false ? "manual" : "automatic";
  }
  $("steam-room").hidden = !active;
  $("leave").disabled = !!status.game_pid;
  const guests = Math.max(0, session.participants - (session.connected ? 1 : 0));
  i18n.text($("peers"), session.pending_play
    ? "Abrindo o jogo na sala…"
    : session.hosting
      ? guests > 0
        ? `${guests} amigo(s) na sua sala.`
        : "Sala aberta. Convide amigos da Steam."
      : session.connected
        ? "Você está na sala do seu amigo."
        : "Conectando à sala…");
  if (session.steam_error && session.steam_error !== lastSteamError) notice(session.steam_error, true);
  lastSteamError = session.steam_error;
  if (previousSession && session.hosting && guests > previousSession.guests) {
    notice("Um amigo entrou na sua sala.");
  }
  const directJoin = !!session.direct_lan_guest_supported && session.steam_auto_join !== false;
  const upgrade = $("steam-direct-upgrade");
  upgrade.hidden = !(status.installed || status.candidate) || !!session.direct_lan_guest_supported;
  if (!upgrade.hidden) i18n.text(upgrade, status.installed
    ? "O launcher usa a instalação qualificada mesmo quando há uma candidata mais recente. Atualize a instalação qualificada para entrar diretamente ou abra LAN Play no jogo."
    : "Atualize o jogo preparado para abrir a lista LAN diretamente. Até lá, navegue até LAN Play no jogo.");
  const joinsChanged = previousSession?.directJoin !== directJoin || previousSession?.hosting !== session.hosting;
  previousSession = { connected: session.connected, guests, hosting: session.hosting, directJoin };
  if (joinsChanged) renderSteam();
  const gameKey = JSON.stringify([status.game_pid, status.game_exit, status.last_report, i18n.language]);
  if (gameKey !== previousGameLog || status.game_pid || $("game-log").getClientRects().length) {
    const gameLog = await api("game/log");
    $("game-log").textContent = gameLog.text || i18n.t("Nenhum teste iniciado.");
    const applied = [...(gameLog.text || "").matchAll(/^\[graphics\] (fsr1|3\.1\.6|4\.1\.2|dlss|native) (\d+x\d+) -> (\d+x\d+)\s*$/gm)].at(-1);
    const methods = {fsr1: "FSR 1", "3.1.6": "FSR 3.1.6", "4.1.2": "FSR 4.1.2", dlss: "DLSS SR", native: i18n.t("Imagem do jogo")};
    graphicsResult = applied ? i18n.t(status.game_pid ? "Em uso" : "Última sessão") + " · " + methods[applied[1]] + " · " + applied[2] + " → " + applied[3] : "";
    if ($("graphics-active")) $("graphics-active").textContent = graphicsResult;
    previousGameLog = gameKey;
  }
  if (status.build.state === "failed" && previousBuildState !== "failed") {
    $("build-log").hidden = false;
    i18n.text(document.querySelector('[data-log="build-log"]'), "Ocultar log");
  }
  previousBuildState = status.build.state;
  for (const [id, path, job] of [
    ["build-log", "log", status.build],
    ["setup-log", "setup/log", status.setup],
    ["dlc-log", "dlc/log", status.dlc_import],
    ["ctgp-log", "ctgp/log", status.ctgp_import],
  ]) {
    const panel = $(id);
    if (!job || job.state === "idle") continue;
    if (!panel.getClientRects().length && job.state !== "running" && logStates.get(id) === job.state) continue;
    const atEnd = panel.scrollTop + panel.clientHeight >= panel.scrollHeight - 30;
    const log = await api(path);
    i18n.log(panel, log.text || job.detail);
    if (atEnd) panel.scrollTop = panel.scrollHeight;
    logStates.set(id, job.state);
  }
  return status;
}
(async () => {
  try {
    await i18n.ready;
    savedConfig = await api("config");
    fieldNames.forEach((key) => ($(key).value = savedConfig[key] || ""));
    if (!savedConfig.base_package && !savedConfig.update_package && savedConfig.exefs) {
      $("source-folder").checked = true;
      $("game-folder").value = savedConfig.exefs.replace(/[\\/]exefs[\\/]?$/i, "");
    }
    showGameSource();
    const status = await refresh();
    const linkedTab = location.hash.slice(1);
    if (linkedTab === "create-mii-to-play") {
      history.replaceState(null, "", "#play");
      await withPilot("play", playSolo);
    }
    else if (["install", "settings", "play", "miis", "session", "support", "fsr"].includes(linkedTab)) showTab(linkedTab);
    else if (!pendingPilotPlay && $("step-build").dataset.state === "done") showTab("play");
    i18n.text($("update-state"), "Versão instalada: " + status.version);
    if (status.updates.configured) api("update/check", {}).then(renderUpdate).catch(() => {});
    else i18n.append($("update-state"), ". Atualizações automáticas não configuradas nesta edição.");
  } catch (error) {
    notice(error.message, true);
  }
  let lastRefreshFailure;
  setInterval(async () => {
    if (refreshPending) return;
    try {
      await refresh();
      lastRefreshFailure = undefined;
    } catch (error) {
      if (lastRefreshFailure !== error.message) notice("Launcher indisponível: " + error.message, true);
      lastRefreshFailure = error.message;
    }
  }, 2000);
})();

window.addEventListener("languagechange", () => refresh().catch((error) => notice(error.message, true)));
