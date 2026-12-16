"""Enable the bufferDeviceAddress device feature even when the guest heap is reached through MK8_GMEM_MAP.

RADV keeps a per-command-buffer list of every buffer object a command buffer references unless the device enables
bufferDeviceAddress (or descriptor indexing); then all allocations sit in one global list. At submission RADV merges
the per-command-buffer lists with a linear search per entry (radv_amdgpu_add_cs_to_bo_list), so the cost grows with
command buffers x buffers per command buffer x list length. Parallel recording (toolchain/parallel_record.py) submits
one primary per segment of draws: with 8 split-screen views at 60 per view on a Steam Machine (Mesa 26.2) the
submission thread spent 77% of its time in that search (Figure-8 Circuit, 14 fps). The feature costs nothing when no
buffer asks for a device address. MK8_DEVICE_BDA=0 restores the pinned behaviour (feature only with g_vk.bda).
"""

OLD = '.bufferDeviceAddress = g_vk.bda, .pNext = &f13};'

NEW = '.bufferDeviceAddress = mk8_device_bda(have12.bufferDeviceAddress, g_vk.bda), .pNext = &f13};'

HELPER_BOUNDARY = 'static void pick_device(void) {\n'

HELPER = '''// MK8 (toolchain/device_bda.py): the device feature, also without the heap's device address (RADV global BO list)
static VkBool32 mk8_device_bda(VkBool32 supported, bool used) {
    const char *v = getenv("MK8_DEVICE_BDA");
    bool on = used || (supported && !(v && v[0] == '0'));
    LOG("[vk] bufferDeviceAddress feature %s%s\\n", on ? "on" : "off", on && !used ? " (driver buffer list only)" : "");
    return on ? VK_TRUE : VK_FALSE;
}

'''


def prepare(runtime):
    device = runtime/'nvn/vulkan/device.c'
    text = device.read_text(encoding='utf-8')
    for boundary in (OLD, HELPER_BOUNDARY):
        if text.count(boundary) != 1:
            raise ValueError(f'Device BDA boundary changed: {boundary[:80]}')
    text = text.replace(OLD, NEW).replace(HELPER_BOUNDARY, HELPER + HELPER_BOUNDARY)
    device.write_text(text, encoding='utf-8')
