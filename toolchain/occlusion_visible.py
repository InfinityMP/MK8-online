"""Eight-player races: an occlusion condition whose reports are still on the GPU draws instead of waiting.

SetRenderEnableConditional in mode 1 ("render if samples passed") culls objects with an occlusion query. When its
two reports are still pending, the executor used to submit and wait for the GPU (in a Windows RTX 2060 eight-player
race, 2026-12-07: ~6 waits a frame, ~10% of the translation thread's time, with the GPU drained each time). In the
race frame examined, every draw under such a condition was an opaque, depth-tested mesh in the scene passes: drawn
while occluded it changes no pixel, the depth test rejects it. So a pending mode-1 condition now renders. An object
can't wrongly disappear (unlike reading another view's stale result), and the reports themselves still resolve
exactly for the game. Known or final conditions keep their exact decision; mode 0 ("render if no samples passed")
keeps the wait.

MK8_OCCL_VISIBLE=1/0 forces it on/off; the default is on with MK8_EIGHT_PLAYERS.
"""

ANCHOR = 'static void exec_list(uint64_t handle, int depth) {\n'
HELPER = '''// MK8 (toolchain/occlusion_visible.py): a pending "render if samples passed" condition draws instead of waiting.
static uint64_t mk8_ov_drawn;
static bool mk8_ov_pending_visible(const uint64_t *q, uint64_t mode) {
    static int on = -1;
    if (on < 0) {
        const char *v = getenv("MK8_OCCL_VISIBLE"), *e = getenv("MK8_EIGHT_PLAYERS");
        on = v ? strcmp(v, "0") != 0 : (e && *e && strcmp(e, "0") != 0);
        LOG("[mk8] pending occlusion conditions draw without waiting: %s\\n", on ? "on" : "off");
    }
    if (!on || !q || mode != 1 || !mk8_oq_pending_pair(q, q + 2)) return false;
    if (!mk8_ov_drawn++ || mk8_ov_drawn % 20000 == 0)
        LOG("[mk8] pending occlusion conditions drawn without waiting: %llu\\n", (unsigned long long)mk8_ov_drawn);
    return true;
}

'''

COND_OLD = '''                else if (mk8_cr_try(q, r->x[0])) st.render_off = false;
                else {
'''
COND_NEW = '''                else if (mk8_cr_try(q, r->x[0])) st.render_off = false;
                else if (mk8_ov_pending_visible(q, r->x[0])) { mk8_cr_live = false; st.render_off = false; }
                else {
'''


def replace(text, old, new, name):
    if text.count(old) != 1:
        raise ValueError(f'Occlusion visible boundary changed: {name}')
    return text.replace(old, new)


def patch_exec(text):
    if 'mk8_ov_pending_visible' in text:
        raise ValueError('Occlusion visible already prepared')
    text = replace(text, ANCHOR, HELPER + ANCHOR, 'exec_list')
    return replace(text, COND_OLD, COND_NEW, 'render enable')


def prepare(runtime):
    path = runtime/'nvn/vulkan/exec.c'
    path.write_text(patch_exec(path.read_text(encoding='utf-8')), encoding='utf-8')
