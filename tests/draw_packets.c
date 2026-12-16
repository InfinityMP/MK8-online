// Compiled proof fixture; the only queue implementation is the prepared buildsync.c.
#include <assert.h>
#include <inttypes.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <vulkan/vulkan.h>
#define LOG(...) do { if (0) fprintf(stderr, __VA_ARGS__); } while (0)
#include "buildsync.c"
#define MK8_DRAW_PACKETS_PROOF 1
#include "draw_packets.inc"
#define H(T, n) ((T)(uintptr_t)(n))
#define CHECK(x) do { VkResult check_result = (x); if (check_result != VK_SUCCESS) { \
    fprintf(stderr, "%s:%d: %s returned %d\n", __FILE__, __LINE__, #x, check_result); abort(); } } while (0)

uint64_t plat_now_ns(void) {
    struct timespec t; assert(!clock_gettime(CLOCK_MONOTONIC, &t));
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}
void plat_sleep_until_ns(uint64_t ns) {
    struct timespec t = {(time_t)(ns / 1000000000), (long)(ns % 1000000000)};
    clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &t, NULL);
}

// Wait-only on the actual queue's completion condition: the caller never borrows a worker pool.
static void wait_only(BuildJob *j) {
    pthread_mutex_lock(&lock);
    while (atomic_load(&j->state) != JOB_DONE) pthread_cond_wait(&done, &lock);
    pthread_mutex_unlock(&lock);
}

typedef struct {
    Mk8DpPass pass;
    Mk8DpDraw draw;
    uint32_t nd, nv;
    Mk8DpDescriptor desc[8];
    Mk8DpVertex vertices[3];
} Raw;

#ifndef MK8_DP_REAL_VULKAN
typedef struct { uint64_t words[12]; } Event;
typedef struct {
    Event events[8192];
    unsigned n, allocated, fail_allocation;
    VkResult begin_result, end_result;
    VkCommandBuffer command;
    VkDescriptorPool pool;
    Mk8DpPass pass;
} Trace;
static _Thread_local Trace *trace;
static VkCommandBuffer executed[MK8_DP_PARTS];
static uint32_t executed_count;
static Event *event(uint64_t kind) {
    assert(trace && trace->n < 8192);
    Event *e = &trace->events[trace->n++];
    memset(e, 0, sizeof *e); e->words[0] = kind; return e;
}
static Event *cmd(VkCommandBuffer cb, uint64_t kind) {
    assert(cb == trace->command); return event(kind);
}
VKAPI_ATTR VkResult VKAPI_CALL vkBeginCommandBuffer(VkCommandBuffer cb, const VkCommandBufferBeginInfo *b) {
    assert(cb == trace->command && b->sType == VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO && !b->pNext);
    assert(b->flags == (VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT | VK_COMMAND_BUFFER_USAGE_RENDER_PASS_CONTINUE_BIT));
    const VkCommandBufferInheritanceInfo *i = b->pInheritanceInfo;
    assert(i && i->sType == VK_STRUCTURE_TYPE_COMMAND_BUFFER_INHERITANCE_INFO && !i->renderPass && !i->framebuffer);
    assert(!i->subpass && !i->occlusionQueryEnable && !i->queryFlags && !i->pipelineStatistics);
    const VkCommandBufferInheritanceRenderingInfo *r = i->pNext;
    assert(r && r->sType == VK_STRUCTURE_TYPE_COMMAND_BUFFER_INHERITANCE_RENDERING_INFO && !r->pNext && !r->flags);
    assert(r->viewMask == trace->pass.view_mask && r->rasterizationSamples == trace->pass.samples);
    assert(r->depthAttachmentFormat == trace->pass.depth && r->stencilAttachmentFormat == trace->pass.stencil);
    assert(r->colorAttachmentCount == trace->pass.color_count);
    assert(!memcmp(r->pColorAttachmentFormats, trace->pass.color, r->colorAttachmentCount * sizeof(VkFormat)));
    return trace->begin_result;
}
VKAPI_ATTR VkResult VKAPI_CALL vkEndCommandBuffer(VkCommandBuffer cb) {
    assert(cb == trace->command); return trace->end_result;
}
VKAPI_ATTR VkResult VKAPI_CALL vkAllocateDescriptorSets(VkDevice device, const VkDescriptorSetAllocateInfo *a, VkDescriptorSet *out) {
    assert(device == H(VkDevice, 1) && a->sType == VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO && !a->pNext);
    assert(a->descriptorPool == trace->pool && a->descriptorSetCount == 1);
    trace->allocated++;
    if (trace->allocated == trace->fail_allocation) return VK_ERROR_OUT_OF_POOL_MEMORY;
    *out = H(VkDescriptorSet, 1000 + trace->allocated);
    Event *e = event(1); e->words[1] = (uintptr_t)*a->pSetLayouts; e->words[2] = (uintptr_t)*out;
    return VK_SUCCESS;
}
VKAPI_ATTR void VKAPI_CALL vkUpdateDescriptorSets(VkDevice device, uint32_t n, const VkWriteDescriptorSet *w,
                                                  uint32_t copies, const VkCopyDescriptorSet *copy) {
    assert(device == H(VkDevice, 1) && !copies && !copy);
    event(2)->words[1] = n;
    for (uint32_t i = 0; i < n; i++) {
        assert(w[i].sType == VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET && !w[i].pNext);
        assert(w[i].descriptorCount == 1 && !w[i].dstArrayElement && !w[i].pTexelBufferView);
        Event *e = event(3);
        e->words[1] = (uintptr_t)w[i].dstSet; e->words[2] = w[i].dstBinding; e->words[3] = w[i].descriptorType;
        if (w[i].descriptorType == VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER) {
            assert(w[i].pImageInfo && !w[i].pBufferInfo);
            e->words[4] = (uintptr_t)w[i].pImageInfo->sampler; e->words[5] = (uintptr_t)w[i].pImageInfo->imageView;
            e->words[6] = w[i].pImageInfo->imageLayout;
        } else {
            assert(w[i].pBufferInfo && !w[i].pImageInfo);
            e->words[4] = (uintptr_t)w[i].pBufferInfo->buffer; e->words[5] = w[i].pBufferInfo->offset;
            e->words[6] = w[i].pBufferInfo->range;
        }
    }
}
VKAPI_ATTR void VKAPI_CALL vkCmdBindPipeline(VkCommandBuffer cb, VkPipelineBindPoint point, VkPipeline pipeline) {
    Event *e = cmd(cb, 4); e->words[1] = point; e->words[2] = (uintptr_t)pipeline;
}
#define SCALAR(name, type, id) VKAPI_ATTR void VKAPI_CALL name(VkCommandBuffer cb, type x) { cmd(cb, id)->words[1] = x; }
SCALAR(vkCmdSetDepthTestEnable, VkBool32, 5)
SCALAR(vkCmdSetDepthWriteEnable, VkBool32, 6)
SCALAR(vkCmdSetDepthCompareOp, VkCompareOp, 7)
SCALAR(vkCmdSetStencilTestEnable, VkBool32, 8)
SCALAR(vkCmdSetCullMode, VkCullModeFlags, 9)
SCALAR(vkCmdSetFrontFace, VkFrontFace, 10)
SCALAR(vkCmdSetPrimitiveTopology, VkPrimitiveTopology, 11)
SCALAR(vkCmdSetPrimitiveRestartEnable, VkBool32, 12)
SCALAR(vkCmdSetDepthBiasEnable, VkBool32, 13)
VKAPI_ATTR void VKAPI_CALL vkCmdSetStencilOp(VkCommandBuffer cb, VkStencilFaceFlags face, VkStencilOp fail,
                                            VkStencilOp pass, VkStencilOp depth_fail, VkCompareOp compare) {
    Event *e = cmd(cb, 14); e->words[1] = face; e->words[2] = fail; e->words[3] = pass;
    e->words[4] = depth_fail; e->words[5] = compare;
}
#define STENCIL(name, id) VKAPI_ATTR void VKAPI_CALL name(VkCommandBuffer cb, VkStencilFaceFlags face, uint32_t value) { \
    Event *e = cmd(cb, id); e->words[1] = face; e->words[2] = value; }
STENCIL(vkCmdSetStencilCompareMask, 15)
STENCIL(vkCmdSetStencilWriteMask, 16)
STENCIL(vkCmdSetStencilReference, 17)
VKAPI_ATTR void VKAPI_CALL vkCmdSetBlendConstants(VkCommandBuffer cb, const float values[4]) {
    memcpy(&cmd(cb, 18)->words[1], values, 4 * sizeof(float));
}
VKAPI_ATTR void VKAPI_CALL vkCmdSetDepthBias(VkCommandBuffer cb, float constant, float clamp, float slope) {
    float values[] = {constant, clamp, slope}; memcpy(&cmd(cb, 19)->words[1], values, sizeof values);
}
VKAPI_ATTR void VKAPI_CALL vkCmdSetViewport(VkCommandBuffer cb, uint32_t first, uint32_t n, const VkViewport *v) {
    assert(first == 0 && n == 1); memcpy(&cmd(cb, 20)->words[1], v, sizeof *v);
}
VKAPI_ATTR void VKAPI_CALL vkCmdSetScissor(VkCommandBuffer cb, uint32_t first, uint32_t n, const VkRect2D *r) {
    assert(first == 0 && n == 1); memcpy(&cmd(cb, 21)->words[1], r, sizeof *r);
}
VKAPI_ATTR void VKAPI_CALL vkCmdBindDescriptorSets(VkCommandBuffer cb, VkPipelineBindPoint point, VkPipelineLayout layout,
    uint32_t first, uint32_t n, const VkDescriptorSet *sets, uint32_t nd, const uint32_t *offsets) {
    assert(!nd && !offsets && n <= 3);
    Event *e = cmd(cb, 22); e->words[1] = point; e->words[2] = (uintptr_t)layout; e->words[3] = first; e->words[4] = n;
    for (uint32_t i = 0; i < n; i++) e->words[5 + i] = (uintptr_t)sets[i];
}
VKAPI_ATTR void VKAPI_CALL vkCmdBindIndexBuffer(VkCommandBuffer cb, VkBuffer buffer, VkDeviceSize offset, VkIndexType type) {
    Event *e = cmd(cb, 23); e->words[1] = (uintptr_t)buffer; e->words[2] = offset; e->words[3] = type;
}
VKAPI_ATTR void VKAPI_CALL vkCmdBindVertexBuffers(VkCommandBuffer cb, uint32_t first, uint32_t n,
                                                const VkBuffer *buffers, const VkDeviceSize *offsets) {
    assert(n == 1); Event *e = cmd(cb, 24); e->words[1] = first; e->words[2] = (uintptr_t)*buffers; e->words[3] = *offsets;
}
VKAPI_ATTR void VKAPI_CALL vkCmdDraw(VkCommandBuffer cb, uint32_t count, uint32_t instances, uint32_t first, uint32_t base) {
    Event *e = cmd(cb, 25); e->words[1] = count; e->words[2] = instances; e->words[3] = first; e->words[4] = base;
}
VKAPI_ATTR void VKAPI_CALL vkCmdDrawIndexed(VkCommandBuffer cb, uint32_t count, uint32_t instances, uint32_t first,
                                          int32_t vertex, uint32_t base) {
    Event *e = cmd(cb, 26); e->words[1] = count; e->words[2] = instances; e->words[3] = first;
    e->words[4] = (uint32_t)vertex; e->words[5] = base;
}
VKAPI_ATTR void VKAPI_CALL vkCmdExecuteCommands(VkCommandBuffer cb, uint32_t n, const VkCommandBuffer *commands) {
    assert(cb == H(VkCommandBuffer, 99) && n && n <= MK8_DP_PARTS);
    executed_count = n; memcpy(executed, commands, n * sizeof *commands);
}
#endif

#include "serial_draw.inc"

typedef struct {
    pthread_t owner;
    unsigned id, issued, resets;
    VkDevice device;
    VkCommandPool commands;
    VkDescriptorPool descriptors;
#ifndef MK8_DP_REAL_VULKAN
    Trace actual, expected;
#endif
} Pool;
static Pool *pools[16];
static unsigned pool_count;
static pthread_mutex_t pools_lock = PTHREAD_MUTEX_INITIALIZER;
static _Thread_local Pool *local;
static JobQueue *queues[4]; // The prepared queue's detached workers are process-lifetime.
static void pool_init(Pool *p);
static VkCommandBuffer secondary(Pool *p);
static Raw raw_draw(Mk8DpPass pass, uint32_t ordinal);

static Pool *thread_pool(void) {
    if (!local) {
        pthread_mutex_lock(&pools_lock);
        assert(pool_count < 16);
        local = calloc(1, sizeof *local); assert(local);
        local->id = ++pool_count; pools[pool_count - 1] = local;
        local->owner = pthread_self(); pool_init(local);
        pthread_mutex_unlock(&pools_lock);
    }
    assert(pthread_equal(local->owner, pthread_self()));
    return local;
}

typedef struct {
    pthread_mutex_t mutex;
    pthread_cond_t condition;
    unsigned ready, finish_count, finish[4];
    int release;
} Gate;
typedef struct {
    BuildJob job;
    Mk8DpWorker worker;
    const Mk8DpPacket *packets;
    Mk8DpPass pass;
    unsigned part, parts;
    Gate *gate;
} Work;

static void record_work(void *arg) {
    Work *w = arg;
    Pool *p = thread_pool();
    VkCommandBuffer cb = secondary(p);
    unsigned first = w->pass.draws * w->part / w->parts, end = w->pass.draws * (w->part + 1) / w->parts;
#ifndef MK8_DP_REAL_VULKAN
    p->actual = (Trace){.command = cb, .pool = p->descriptors, .pass = w->pass}; trace = &p->actual;
#endif
    CHECK(mk8_dp_begin(&w->worker, p->device, cb, p->descriptors, &w->pass, first, end - first));
    for (unsigned i = first; i < end; i++) CHECK(mk8_dp_emit(&w->worker, &w->packets[i]));
    CHECK(mk8_dp_end(&w->worker));
#ifndef MK8_DP_REAL_VULKAN
    p->expected = (Trace){.command = cb, .pool = p->descriptors, .pass = w->pass}; trace = &p->expected;
    for (unsigned i = first; i < end; i++) {
        Raw r = raw_draw(w->pass, i); serial_draw(p->device, cb, p->descriptors, &r);
    }
    assert(p->actual.n == p->expected.n);
    assert(!memcmp(p->actual.events, p->expected.events, p->actual.n * sizeof(Event)));
#endif
    if (w->gate) {
        Gate *g = w->gate;
        pthread_mutex_lock(&g->mutex);
        g->ready++; pthread_cond_broadcast(&g->condition);
        while (g->release != (int)w->part) pthread_cond_wait(&g->condition, &g->mutex);
        g->finish[g->finish_count++] = w->part;
        pthread_mutex_unlock(&g->mutex);
    }
}

#ifndef MK8_DP_REAL_VULKAN
__attribute__((noinline)) static void poison(void *memory, size_t size) {
    volatile unsigned char *p = memory;
    while (size--) *p++ = 0xa5;
}
#endif
static Mk8DpPacket *packets_make(Mk8DpPass pass) {
    Mk8DpPacket *packets = calloc(pass.draws, sizeof *packets); assert(packets);
    for (unsigned i = 0; i < pass.draws; i++) {
        Raw r = raw_draw(pass, i);
        CHECK(mk8_dp_make(&packets[i], &r.pass, i, &r.draw, r.nd, r.desc, r.nv, r.vertices));
#ifndef MK8_DP_REAL_VULKAN
        poison(&r, sizeof r);
        assert(mk8_dp_validate(&packets[i]) == VK_SUCCESS);
#endif
    }
    return packets;
}

#ifndef MK8_DP_REAL_VULKAN
static void pool_init(Pool *p) {
    p->device = H(VkDevice, 1); p->commands = H(VkCommandPool, 100 + p->id);
    p->descriptors = H(VkDescriptorPool, 200 + p->id);
}
static VkCommandBuffer secondary(Pool *p) { return H(VkCommandBuffer, 100000 * p->id + ++p->issued); }
static Mk8DpPass pass_make(uint64_t sequence, unsigned draws) {
    return (Mk8DpPass){.id = 17, .sequence = sequence, .generation = sequence + 100, .draws = draws,
        .whole_pass = true, .color_count = 2, .color = {VK_FORMAT_R8G8B8A8_UNORM, VK_FORMAT_R16G16B16A16_SFLOAT},
        .depth = VK_FORMAT_D24_UNORM_S8_UINT, .stencil = VK_FORMAT_D24_UNORM_S8_UINT,
        .samples = VK_SAMPLE_COUNT_4_BIT, .view_mask = 3};
}
static Raw raw_draw(Mk8DpPass pass, uint32_t ordinal) {
    Raw r = {.pass = pass, .nd = 6, .nv = 3};
    r.draw = (Mk8DpDraw){.generation = pass.generation, .pipeline = H(VkPipeline, 20 + ordinal % 2),
        .layout = H(VkPipelineLayout, 30), .sets = {H(VkDescriptorSetLayout, 40), H(VkDescriptorSetLayout, 41), H(VkDescriptorSetLayout, 42)},
        .set_count = 2 + ordinal % 2, .vertex_mask = (1u << 16) | (1u << 7) | 1,
        .pipeline_ready = true, .indexed = ordinal % 2, .index_buffer = H(VkBuffer, 50),
        .index_offset = 8, .index_bytes = 8192, .index_type = ordinal % 3 ? VK_INDEX_TYPE_UINT16 : VK_INDEX_TYPE_UINT32,
        .count = 9 + ordinal, .instances = 2 + ordinal % 3, .first = ordinal % 2 ? 0 : 7,
        .first_instance = 13 + ordinal, .vertex_offset = ordinal % 2 ? -3 : 0};
    r.draw.dynamic = (Mk8DpDynamic){.viewport = {1, 73, 120, -72, 0.1f, 0.9f}, .scissor = {{3, 4}, {50, 60}},
        .blend = {0.1f, 0.3f, 0.7f, 0.9f}, .bias = {1.5f, 0.25f, 3.0f}, .depth_test = true,
        .depth_write = ordinal % 2, .stencil_test = true, .bias_enable = true, .restart = true,
        .depth_compare = VK_COMPARE_OP_GREATER_OR_EQUAL, .cull = VK_CULL_MODE_BACK_BIT,
        .front = VK_FRONT_FACE_CLOCKWISE, .topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_STRIP,
        .stencil = {{VK_STENCIL_OP_ZERO, VK_STENCIL_OP_REPLACE, VK_STENCIL_OP_INVERT, VK_COMPARE_OP_EQUAL, 0x73, 0x24, 11},
                    {VK_STENCIL_OP_INCREMENT_AND_WRAP, VK_STENCIL_OP_DECREMENT_AND_CLAMP, VK_STENCIL_OP_KEEP,
                     VK_COMPARE_OP_NOT_EQUAL, 0x45, 0x67, 29}}};
    for (unsigned i = 0; i < 6; i++) {
        r.desc[i] = (Mk8DpDescriptor){.generation = pass.generation, .set = i % 2, .binding = 3 + i,
            .type = VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER,
            .value.buffer = {H(VkBuffer, 60 + i), 256 * (i + ordinal), 64 + i * 16}};
    }
    r.desc[1].binding = 32; r.desc[1].type = VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER;
    r.desc[1].value.image = (VkDescriptorImageInfo){H(VkSampler, 70), H(VkImageView, 71 + ordinal), VK_IMAGE_LAYOUT_GENERAL};
    r.desc[2].binding = 20; r.desc[2].type = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
    r.desc[4].binding = 18; r.desc[5].binding = 19;
    if (r.draw.set_count == 3) r.desc[r.nd++] = (Mk8DpDescriptor){.generation = pass.generation, .set = 2,
        .binding = 0, .type = VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, .value.buffer = {H(VkBuffer, 72), 0, 256}};
    for (unsigned i = 0; i < 3; i++) r.vertices[i] = (Mk8DpVertex){pass.generation, H(VkBuffer, 80 + i), i * 32,
        i == 2 ? 16 : i * 7};
    return r;
}

static VkResult reset_fixture_pool(Pool *p, const Mk8DpBatch *b) {
    if (!b->retired) return MK8_DP_INVALID;
    p->resets++; return VK_SUCCESS;
}
static void validation_tests(void) {
    Pool *pool = thread_pool();
    Raw r = raw_draw(pass_make(10, 2), 0);
    Mk8DpPacket p, bad;
    CHECK(mk8_dp_make(&p, &r.pass, 0, &r.draw, r.nd, r.desc, r.nv, r.vertices));
#define REJECT(change) do { bad = p; change; assert(mk8_dp_validate(&bad) == MK8_DP_INVALID); } while (0)
    REJECT(bad.descriptor_count = MK8_DP_DESCRIPTORS + 1);
    REJECT(bad.vertex_count = MK8_DP_VERTICES + 1);
    REJECT(bad.draw.set_count = 4);
    REJECT(bad.draw.set_count = 1);
    REJECT(bad.draw.pipeline_ready = false);
    REJECT(bad.draw.pipeline = VK_NULL_HANDLE);
    REJECT(bad.draw.layout = VK_NULL_HANDLE);
    REJECT(bad.pass.whole_pass = false);
    REJECT(bad.pass.draws = MK8_DP_DRAWS + 1);
    REJECT(bad.pass.color_count = 9);
    REJECT(bad.pass.samples = 3);
    REJECT(bad.pass.sequence = 0);
    REJECT(bad.ordinal = bad.pass.draws);
    REJECT(bad.draw.generation++);
    REJECT(bad.descriptors[0].generation++);
    REJECT(bad.vertices[0].generation++);
    REJECT(bad.vertices[0].binding = 17);
    REJECT(bad.vertices[1].binding = bad.vertices[0].binding);
    REJECT(bad.draw.vertex_mask = 0);
    REJECT(bad.descriptors[0].set = 3);
    REJECT(bad.descriptors[0].value.buffer.range = 0);
    REJECT(bad.descriptors[0].value.buffer.offset = UINT64_MAX);
    REJECT(bad.descriptors[0].type = VK_DESCRIPTOR_TYPE_STORAGE_IMAGE);
    REJECT(bad.descriptors[0] = bad.descriptors[1]);
    REJECT(bad.descriptors[1].value.image.imageView = VK_NULL_HANDLE);
    REJECT(bad.draw.dynamic.viewport.height = 0);
    REJECT(bad.draw.dynamic.viewport.minDepth = NAN);
    REJECT(bad.draw.first = UINT32_MAX);
    REJECT(bad.draw.first_instance = UINT32_MAX);
    REJECT(bad.draw.indexed = true; bad.draw.first = 0; bad.draw.index_bytes = 10);
    REJECT(bad.draw.indexed = true; bad.draw.first = 0; bad.draw.index_type = VK_INDEX_TYPE_UINT8_EXT);
    for (unsigned hazard = 1; hazard <= MK8_DP_MUTATION; hazard <<= 1) {
        REJECT(bad.pass.hazards = hazard); REJECT(bad.draw.hazards = hazard);
    }
    REJECT(bad.pass.hazards = 0x80000000);
#undef REJECT
    assert(mk8_dp_make(&bad, &r.pass, 0, &r.draw, MK8_DP_DESCRIPTORS + 1, r.desc, r.nv, r.vertices) == MK8_DP_INVALID);
    assert(mk8_dp_make(&bad, &r.pass, 0, &r.draw, r.nd, NULL, r.nv, r.vertices) == MK8_DP_INVALID);
    // The exact descriptor bound is accepted (including bindings above 63), never truncated.
    bad = p; bad.descriptor_count = MK8_DP_DESCRIPTORS;
    for (unsigned i = 0; i < MK8_DP_DESCRIPTORS; i++) { bad.descriptors[i] = p.descriptors[0]; bad.descriptors[i].binding = i; }
    bad.vertex_count = MK8_DP_VERTICES; bad.draw.vertex_mask = (1u << MK8_DP_VERTICES) - 1;
    for (unsigned i = 0; i < MK8_DP_VERTICES; i++) { bad.vertices[i] = p.vertices[0]; bad.vertices[i].binding = i; }
    CHECK(mk8_dp_validate(&bad));
    VkCommandBuffer bound_cb = secondary(pool);
    pool->actual = (Trace){.command = bound_cb, .pool = pool->descriptors, .pass = p.pass}; trace = &pool->actual;
    Mk8DpWorker bound_worker;
    CHECK(mk8_dp_begin(&bound_worker, pool->device, bound_cb, pool->descriptors, &p.pass, 0, 1));
    CHECK(mk8_dp_emit(&bound_worker, &bad)); CHECK(mk8_dp_end(&bound_worker));
    unsigned descriptors_seen = 0, vertices_seen = 0;
    for (unsigned i = 0; i < trace->n; i++) {
        descriptors_seen += trace->events[i].words[0] == 3; vertices_seen += trace->events[i].words[0] == 24;
    }
    assert(descriptors_seen == MK8_DP_DESCRIPTORS && vertices_seen == MK8_DP_VERTICES);
    Mk8DpBatch bounds;
    assert(mk8_dp_batch(&bounds, &p.pass, MK8_DP_PARTS + 1) == MK8_DP_INVALID);
    assert(mk8_dp_batch(&bounds, &p.pass, p.pass.draws + 1) == MK8_DP_INVALID);
    assert(mk8_dp_batch(&bounds, &p.pass, 0) == MK8_DP_INVALID);
    bounds = (Mk8DpBatch){.pass = p.pass, .parts = MK8_DP_PARTS + 1};
    assert(mk8_dp_join(&bounds) == MK8_DP_INVALID);
    for (unsigned scenario = 0; scenario < 10; scenario++) {
        VkCommandBuffer cb = secondary(pool);
        pool->actual = (Trace){.command = cb, .pool = pool->descriptors, .pass = p.pass}; trace = &pool->actual;
        Mk8DpWorker w;
        if (scenario == 0) trace->begin_result = VK_ERROR_DEVICE_LOST;
        VkResult result = mk8_dp_begin(&w, pool->device, cb, pool->descriptors, &p.pass, 0, 1);
        if (scenario == 0) { assert(result == VK_ERROR_DEVICE_LOST); assert(mk8_dp_end(&w) == result); continue; }
        CHECK(result);
        bad = p;
        if (scenario == 1) bad.pass.id++;
        if (scenario == 2) bad.pass.sequence++;
        if (scenario == 3) bad.pass.generation++;
        if (scenario == 4) bad.pass.color[0] = VK_FORMAT_R8_UNORM;
        if (scenario == 5) bad.pass.view_mask++;
        if (scenario == 6) bad.ordinal++;
        if (scenario < 7) {
            assert(mk8_dp_emit(&w, &bad) == MK8_DP_INVALID); assert(trace->n == 0);
            assert(mk8_dp_end(&w) == MK8_DP_INVALID); continue;
        }
        if (scenario == 7) trace->fail_allocation = 2;
        result = mk8_dp_emit(&w, &bad);
        if (scenario == 7) {
            assert(result == VK_ERROR_OUT_OF_POOL_MEMORY && !w.emitted);
            assert(mk8_dp_emit(&w, &p) == result && mk8_dp_end(&w) == result);
            for (unsigned i = 0; i < trace->n; i++) assert(trace->events[i].words[0] != 25 && trace->events[i].words[0] != 26);
            continue;
        }
        CHECK(result);
        if (scenario == 8) {
            trace->end_result = VK_ERROR_DEVICE_LOST;
            assert(mk8_dp_end(&w) == VK_ERROR_DEVICE_LOST && !w.ended);
        } else { CHECK(mk8_dp_end(&w)); assert(mk8_dp_emit(&w, &p) == MK8_DP_INVALID); }
    }
    puts("bounds, hazards, generations and Vulkan error propagation: passed");
}

static void queue_test(unsigned workers, unsigned repetitions) {
    queues[0] = jobq_create(workers);
    for (unsigned iteration = 0; iteration < repetitions; iteration++) {
        Mk8DpPass pass = pass_make(iteration + 20, 13 + iteration % 83);
        Mk8DpPacket *packets = packets_make(pass);
        Mk8DpBatch batch; CHECK(mk8_dp_batch(&batch, &pass, workers));
        assert(mk8_dp_join(&batch) == MK8_DP_INVALID);
        assert(mk8_dp_retire(&batch, &pass, UINT64_MAX) == MK8_DP_INVALID);
        Gate gate = {.mutex = PTHREAD_MUTEX_INITIALIZER, .condition = PTHREAD_COND_INITIALIZER, .release = -1};
        Work work[4] = {0};
        for (unsigned i = 0; i < workers; i++) {
            work[i].packets = packets; work[i].pass = pass; work[i].part = i; work[i].parts = workers; work[i].gate = &gate;
            jobq_submit(queues[0], &work[i].job, record_work, &work[i]);
        }
        pthread_mutex_lock(&gate.mutex);
        while (gate.ready != workers) pthread_cond_wait(&gate.condition, &gate.mutex);
        pthread_mutex_unlock(&gate.mutex);
        assert(mk8_dp_retire(&batch, &pass, UINT64_MAX) == MK8_DP_INVALID);
        assert(reset_fixture_pool(pools[0], &batch) == MK8_DP_INVALID);
        for (unsigned i = 0; i < workers; i++) {
            assert(atomic_load(&work[i].job.state) == JOB_RUNNING);
            assert(mk8_dp_accept(&batch, i, &work[i].worker, false) == MK8_DP_INVALID);
        }
        for (unsigned n = workers; n; n--) {
            unsigned i = n - 1;
            pthread_mutex_lock(&gate.mutex); gate.release = i; pthread_cond_broadcast(&gate.condition); pthread_mutex_unlock(&gate.mutex);
            wait_only(&work[i].job);
            Mk8DpWorker wrong = work[i].worker; wrong.pass.sequence++;
            assert(mk8_dp_accept(&batch, i, &wrong, true) == MK8_DP_INVALID);
            wrong = work[i].worker; wrong.result = VK_ERROR_DEVICE_LOST;
            assert(mk8_dp_accept(&batch, i, &wrong, true) == VK_ERROR_DEVICE_LOST);
            CHECK(mk8_dp_accept(&batch, i, &work[i].worker, atomic_load(&work[i].job.state) == JOB_DONE));
            assert(mk8_dp_accept(&batch, i, &work[i].worker, atomic_load(&work[i].job.state) == JOB_DONE) == MK8_DP_INVALID);
        }
        build_drain(); assert(!build_inflight());
        for (unsigned i = 0; i < workers; i++) assert(gate.finish[i] == workers - 1 - i);
        CHECK(mk8_dp_join(&batch));
        assert(mk8_dp_retire(&batch, &pass, UINT64_MAX) == MK8_DP_INVALID);
        assert(mk8_dp_execute(&batch, H(VkCommandBuffer, 99), &pass, 0) == MK8_DP_INVALID);
        Mk8DpPass wrong = pass; wrong.samples = VK_SAMPLE_COUNT_1_BIT;
        assert(mk8_dp_execute(&batch, H(VkCommandBuffer, 99), &wrong, VK_RENDERING_CONTENTS_SECONDARY_COMMAND_BUFFERS_BIT) == MK8_DP_INVALID);
        CHECK(mk8_dp_execute(&batch, H(VkCommandBuffer, 99), &pass, VK_RENDERING_CONTENTS_SECONDARY_COMMAND_BUFFERS_BIT));
        assert(executed_count == workers);
        for (unsigned i = 0; i < workers; i++) assert(executed[i] == work[i].worker.command);
        assert(mk8_dp_submitted(&batch, VK_ERROR_DEVICE_LOST) == VK_ERROR_DEVICE_LOST);
        assert(mk8_dp_retire(&batch, &pass, pass.sequence) == MK8_DP_INVALID);
        CHECK(mk8_dp_submitted(&batch, VK_SUCCESS));
        assert(mk8_dp_retire(&batch, &pass, pass.sequence - 1) == MK8_DP_INVALID);
        wrong = pass; wrong.generation++;
        assert(mk8_dp_retire(&batch, &wrong, pass.sequence) == MK8_DP_INVALID);
        CHECK(mk8_dp_retire(&batch, &pass, pass.sequence));
        assert(mk8_dp_retire(&batch, &pass, pass.sequence) == MK8_DP_INVALID);
        for (unsigned i = 0; i < pool_count; i++) CHECK(reset_fixture_pool(pools[i], &batch));
        free(packets);
        pthread_cond_destroy(&gate.condition); pthread_mutex_destroy(&gate.mutex);
    }
    // Exercise the prepared stealing path on the caller's OWN TLS resources.
    queues[1] = jobq_create(0);
    Mk8DpPass pass = pass_make(1000, 7);
    Mk8DpPacket *packets = packets_make(pass);
    Work w = {.packets = packets, .pass = pass, .parts = 1};
    Pool *own = thread_pool();
    unsigned issued = own->issued;
    jobq_submit(queues[1], &w.job, record_work, &w);
    job_run_or_wait(queues[1], &w.job); build_drain();
    assert(own->issued == issued + 1 && atomic_load(&w.job.state) == JOB_DONE);
    free(packets);
    printf("%u workers: %u reverse-finish epochs, serial call/descriptor equivalence, retirement and TLS steal passed; packet=%zu bytes\n",
           workers, repetitions, sizeof(Mk8DpPacket));
}
int main(int argc, char **argv) {
    unsigned workers = argc > 1 ? (unsigned)atoi(argv[1]) : 4;
    unsigned repetitions = argc > 2 ? (unsigned)atoi(argv[2]) : 100;
    assert(workers == 1 || workers == 2 || workers == 4);
    validation_tests(); queue_test(workers, repetitions);
    return 0;
}
#else
#include <shaderc/shaderc.h>
enum { WIDTH = 32, HEIGHT = 32, DRAWS = 512, SAMPLES = 9 };
static struct {
    VkInstance instance;
    VkPhysicalDevice physical;
    VkDevice device;
    VkQueue queue;
    uint32_t family;
    VkPhysicalDeviceMemoryProperties memory;
    VkBuffer data, readback;
    VkDeviceMemory data_memory, readback_memory, target_memory, texture_memory;
    void *mapped_data, *mapped_readback;
    VkDeviceSize stride, data_bytes;
    VkImage target, texture;
    VkImageView target_view, texture_view;
    VkSampler sampler;
    VkDescriptorSetLayout sets[2];
    VkPipelineLayout layout;
    VkPipeline pipeline;
    VkFence fence;
    bool retired;
} gpu;

static uint32_t memory_type(uint32_t bits, VkMemoryPropertyFlags flags) {
    for (uint32_t i = 0; i < gpu.memory.memoryTypeCount; i++)
        if ((bits & (1u << i)) && (gpu.memory.memoryTypes[i].propertyFlags & flags) == flags) return i;
    fprintf(stderr, "Required memory type unavailable\n"); exit(77);
}
static void buffer_create(VkDeviceSize size, VkBufferUsageFlags usage, VkBuffer *buffer, VkDeviceMemory *memory, void **map) {
    VkBufferCreateInfo b = {.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = size, .usage = usage};
    CHECK(vkCreateBuffer(gpu.device, &b, NULL, buffer));
    VkMemoryRequirements req; vkGetBufferMemoryRequirements(gpu.device, *buffer, &req);
    VkMemoryAllocateInfo a = {.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, .allocationSize = req.size,
        .memoryTypeIndex = memory_type(req.memoryTypeBits, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT)};
    CHECK(vkAllocateMemory(gpu.device, &a, NULL, memory)); CHECK(vkBindBufferMemory(gpu.device, *buffer, *memory, 0));
    CHECK(vkMapMemory(gpu.device, *memory, 0, VK_WHOLE_SIZE, 0, map));
}
static void image_create(unsigned width, unsigned height, VkImageUsageFlags usage,
                         VkImage *image, VkDeviceMemory *memory, VkImageView *view) {
    VkImageCreateInfo i = {.sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO, .imageType = VK_IMAGE_TYPE_2D,
        .format = VK_FORMAT_R8G8B8A8_UNORM, .extent = {width, height, 1}, .mipLevels = 1, .arrayLayers = 1,
        .samples = VK_SAMPLE_COUNT_1_BIT, .tiling = VK_IMAGE_TILING_OPTIMAL, .usage = usage};
    CHECK(vkCreateImage(gpu.device, &i, NULL, image));
    VkMemoryRequirements req; vkGetImageMemoryRequirements(gpu.device, *image, &req);
    VkMemoryAllocateInfo a = {.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, .allocationSize = req.size,
        .memoryTypeIndex = memory_type(req.memoryTypeBits, 0)};
    CHECK(vkAllocateMemory(gpu.device, &a, NULL, memory)); CHECK(vkBindImageMemory(gpu.device, *image, *memory, 0));
    VkImageViewCreateInfo v = {.sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO, .image = *image,
        .viewType = VK_IMAGE_VIEW_TYPE_2D, .format = VK_FORMAT_R8G8B8A8_UNORM,
        .subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1}};
    CHECK(vkCreateImageView(gpu.device, &v, NULL, view));
}
static VkShaderModule shader(shaderc_shader_kind kind, const char *source) {
    shaderc_compiler_t compiler = shaderc_compiler_initialize(); assert(compiler);
    shaderc_compile_options_t options = shaderc_compile_options_initialize(); assert(options);
    shaderc_compile_options_set_target_env(options, shaderc_target_env_vulkan, shaderc_env_version_vulkan_1_3);
    shaderc_compilation_result_t result = shaderc_compile_into_spv(compiler, source, strlen(source), kind, "proof", "main", options);
    if (shaderc_result_get_compilation_status(result) != shaderc_compilation_status_success) {
        fprintf(stderr, "%s\n", shaderc_result_get_error_message(result)); abort();
    }
    VkShaderModuleCreateInfo c = {.sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
        .codeSize = shaderc_result_get_length(result), .pCode = (const uint32_t *)shaderc_result_get_bytes(result)};
    VkShaderModule module; CHECK(vkCreateShaderModule(gpu.device, &c, NULL, &module));
    shaderc_result_release(result); shaderc_compile_options_release(options); shaderc_compiler_release(compiler);
    return module;
}
static void pipeline_create(void) {
    VkDescriptorSetLayoutBinding bindings[] = {
        {0, VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, 1, VK_SHADER_STAGE_VERTEX_BIT, NULL},
        {0, VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, 1, VK_SHADER_STAGE_FRAGMENT_BIT, NULL},
        {32, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, 1, VK_SHADER_STAGE_FRAGMENT_BIT, NULL},
        {20, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1, VK_SHADER_STAGE_FRAGMENT_BIT, NULL}};
    for (unsigned i = 0; i < 2; i++) {
        VkDescriptorSetLayoutCreateInfo c = {.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
            .bindingCount = i ? 3 : 1, .pBindings = &bindings[i]};
        CHECK(vkCreateDescriptorSetLayout(gpu.device, &c, NULL, &gpu.sets[i]));
    }
    VkPipelineLayoutCreateInfo l = {.sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO, .setLayoutCount = 2, .pSetLayouts = gpu.sets};
    CHECK(vkCreatePipelineLayout(gpu.device, &l, NULL, &gpu.layout));
    VkShaderModule vertex = shader(shaderc_vertex_shader,
        "#version 450\nlayout(location=0) in vec2 p; layout(set=0,binding=0) uniform V {vec4 offset;} v;"
        "void main(){gl_Position=vec4(p+v.offset.xy,0,1);}");
    VkShaderModule fragment = shader(shaderc_fragment_shader,
        "#version 450\nlayout(location=0) out vec4 outColor; layout(set=1,binding=0) uniform C {vec4 color;} c;"
        "layout(set=1,binding=32) uniform sampler2D tex; layout(set=1,binding=20) readonly buffer S {vec4 scale;} s;"
        "void main(){outColor=c.color*texture(tex,vec2(0.5))*s.scale;}");
    VkPipelineShaderStageCreateInfo stages[] = {
        {.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_VERTEX_BIT, .module = vertex, .pName = "main"},
        {.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_FRAGMENT_BIT, .module = fragment, .pName = "main"}};
    VkVertexInputBindingDescription binding = {0, 8, VK_VERTEX_INPUT_RATE_VERTEX};
    VkVertexInputAttributeDescription attr = {0, 0, VK_FORMAT_R32G32_SFLOAT, 0};
    VkPipelineVertexInputStateCreateInfo vi = {.sType = VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO,
        .vertexBindingDescriptionCount = 1, .pVertexBindingDescriptions = &binding,
        .vertexAttributeDescriptionCount = 1, .pVertexAttributeDescriptions = &attr};
    VkPipelineInputAssemblyStateCreateInfo ia = {.sType = VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,
        .topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST};
    VkPipelineViewportStateCreateInfo vp = {.sType = VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO, .viewportCount = 1, .scissorCount = 1};
    VkPipelineRasterizationStateCreateInfo rs = {.sType = VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO,
        .polygonMode = VK_POLYGON_MODE_FILL, .lineWidth = 1};
    VkPipelineMultisampleStateCreateInfo ms = {.sType = VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,
        .rasterizationSamples = VK_SAMPLE_COUNT_1_BIT};
    VkPipelineDepthStencilStateCreateInfo ds = {.sType = VK_STRUCTURE_TYPE_PIPELINE_DEPTH_STENCIL_STATE_CREATE_INFO};
    VkPipelineColorBlendAttachmentState attachment = {.colorWriteMask = 15};
    VkPipelineColorBlendStateCreateInfo blend = {.sType = VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO,
        .attachmentCount = 1, .pAttachments = &attachment};
    VkDynamicState states[] = {VK_DYNAMIC_STATE_VIEWPORT, VK_DYNAMIC_STATE_SCISSOR, VK_DYNAMIC_STATE_DEPTH_BIAS,
        VK_DYNAMIC_STATE_BLEND_CONSTANTS, VK_DYNAMIC_STATE_STENCIL_COMPARE_MASK, VK_DYNAMIC_STATE_STENCIL_WRITE_MASK,
        VK_DYNAMIC_STATE_STENCIL_REFERENCE, VK_DYNAMIC_STATE_CULL_MODE, VK_DYNAMIC_STATE_FRONT_FACE,
        VK_DYNAMIC_STATE_PRIMITIVE_TOPOLOGY, VK_DYNAMIC_STATE_DEPTH_TEST_ENABLE, VK_DYNAMIC_STATE_DEPTH_WRITE_ENABLE,
        VK_DYNAMIC_STATE_DEPTH_COMPARE_OP, VK_DYNAMIC_STATE_STENCIL_TEST_ENABLE, VK_DYNAMIC_STATE_STENCIL_OP,
        VK_DYNAMIC_STATE_DEPTH_BIAS_ENABLE, VK_DYNAMIC_STATE_PRIMITIVE_RESTART_ENABLE};
    VkPipelineDynamicStateCreateInfo dynamic = {.sType = VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO,
        .dynamicStateCount = sizeof states / sizeof states[0], .pDynamicStates = states};
    VkFormat format = VK_FORMAT_R8G8B8A8_UNORM;
    VkPipelineRenderingCreateInfo rendering = {.sType = VK_STRUCTURE_TYPE_PIPELINE_RENDERING_CREATE_INFO,
        .colorAttachmentCount = 1, .pColorAttachmentFormats = &format};
    VkGraphicsPipelineCreateInfo c = {.sType = VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO, .pNext = &rendering,
        .stageCount = 2, .pStages = stages, .pVertexInputState = &vi, .pInputAssemblyState = &ia,
        .pViewportState = &vp, .pRasterizationState = &rs, .pMultisampleState = &ms, .pDepthStencilState = &ds,
        .pColorBlendState = &blend, .pDynamicState = &dynamic, .layout = gpu.layout};
    CHECK(vkCreateGraphicsPipelines(gpu.device, VK_NULL_HANDLE, 1, &c, NULL, &gpu.pipeline));
    vkDestroyShaderModule(gpu.device, vertex, NULL); vkDestroyShaderModule(gpu.device, fragment, NULL);
}
static void pool_init(Pool *p) {
    p->device = gpu.device;
    VkCommandPoolCreateInfo commands = {.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO, .queueFamilyIndex = gpu.family};
    CHECK(vkCreateCommandPool(gpu.device, &commands, NULL, &p->commands));
    VkDescriptorPoolSize sizes[] = {{VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, 2 * DRAWS},
        {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, DRAWS}, {VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, DRAWS}};
    VkDescriptorPoolCreateInfo descriptors = {.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
        .maxSets = 2 * DRAWS, .poolSizeCount = 3, .pPoolSizes = sizes};
    CHECK(vkCreateDescriptorPool(gpu.device, &descriptors, NULL, &p->descriptors));
}
static VkCommandBuffer allocate_command(Pool *p, VkCommandBufferLevel level) {
    VkCommandBufferAllocateInfo a = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        .commandPool = p->commands, .level = level, .commandBufferCount = 1};
    VkCommandBuffer cb; CHECK(vkAllocateCommandBuffers(gpu.device, &a, &cb)); return cb;
}
static VkCommandBuffer secondary(Pool *p) { return allocate_command(p, VK_COMMAND_BUFFER_LEVEL_SECONDARY); }
static Raw raw_draw(Mk8DpPass pass, uint32_t ordinal) {
    Raw r = {.pass = pass, .nd = 4, .nv = 1};
    r.draw = (Mk8DpDraw){.generation = pass.generation, .pipeline = gpu.pipeline, .layout = gpu.layout,
        .sets = {gpu.sets[0], gpu.sets[1]}, .set_count = 2, .vertex_mask = 1, .pipeline_ready = true,
        .indexed = ordinal % 2, .index_buffer = gpu.data, .index_offset = gpu.stride, .index_bytes = gpu.data_bytes,
        .index_type = VK_INDEX_TYPE_UINT32, .count = 3, .instances = 1, .first_instance = ordinal % 7};
    r.draw.dynamic = (Mk8DpDynamic){.viewport = {0, HEIGHT, WIDTH, -HEIGHT, 0, 1}, .scissor = {{0, 0}, {WIDTH, HEIGHT}},
        .depth_compare = VK_COMPARE_OP_ALWAYS, .topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST};
    r.vertices[0] = (Mk8DpVertex){pass.generation, gpu.data, 0, 0};
    r.desc[0] = (Mk8DpDescriptor){.generation = pass.generation, .set = 0, .binding = 0,
        .type = VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, .value.buffer = {gpu.data, 2 * gpu.stride, 16}};
    r.desc[1] = (Mk8DpDescriptor){.generation = pass.generation, .set = 1, .binding = 0,
        .type = VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, .value.buffer = {gpu.data, (4 + ordinal) * gpu.stride, 16}};
    r.desc[2] = (Mk8DpDescriptor){.generation = pass.generation, .set = 1, .binding = 32,
        .type = VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER,
        .value.image = {gpu.sampler, gpu.texture_view, VK_IMAGE_LAYOUT_GENERAL}};
    r.desc[3] = (Mk8DpDescriptor){.generation = pass.generation, .set = 1, .binding = 20,
        .type = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .value.buffer = {gpu.data, 3 * gpu.stride, 16}};
    return r;
}
static void barrier(VkCommandBuffer cb, VkImage image, VkImageLayout old, VkImageLayout next,
                    VkPipelineStageFlags src, VkPipelineStageFlags dst, VkAccessFlags src_access, VkAccessFlags dst_access) {
    VkImageMemoryBarrier b = {.sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER, .oldLayout = old, .newLayout = next,
        .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED, .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
        .srcAccessMask = src_access, .dstAccessMask = dst_access, .image = image,
        .subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1}};
    vkCmdPipelineBarrier(cb, src, dst, 0, 0, NULL, 0, NULL, 1, &b);
}
static void submit_wait(VkCommandBuffer cb, Mk8DpBatch *batch) {
    gpu.retired = false;
    CHECK(vkResetFences(gpu.device, 1, &gpu.fence));
    VkSubmitInfo s = {.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &cb};
    VkResult result = vkQueueSubmit(gpu.queue, 1, &s, gpu.fence);
    if (batch) CHECK(mk8_dp_submitted(batch, result)); else CHECK(result);
    CHECK(vkWaitForFences(gpu.device, 1, &gpu.fence, VK_TRUE, UINT64_MAX));
    if (batch) CHECK(mk8_dp_retire(batch, &batch->pass, batch->pass.sequence));
    gpu.retired = true;
}
static void reset_pools(void) {
    assert(gpu.retired && !build_inflight());
    // All jobs joined: the coordinator temporarily owns the otherwise thread-local pools.
    for (unsigned i = 0; i < pool_count; i++) {
        CHECK(vkResetCommandPool(gpu.device, pools[i]->commands, 0));
        CHECK(vkResetDescriptorPool(gpu.device, pools[i]->descriptors, 0));
    }
}
static void gpu_init(void) {
    VkApplicationInfo app = {.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO, .pApplicationName = "bounded recording proof", .apiVersion = VK_API_VERSION_1_3};
    VkInstanceCreateInfo instance = {.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &app};
    VkResult result = vkCreateInstance(&instance, NULL, &gpu.instance);
    if (result != VK_SUCCESS) { printf("Vulkan instance unavailable: %d\n", result); exit(77); }
    uint32_t count = 1; result = vkEnumeratePhysicalDevices(gpu.instance, &count, &gpu.physical);
    if ((result != VK_SUCCESS && result != VK_INCOMPLETE) || !count) { puts("No Vulkan physical device"); exit(77); }
    VkPhysicalDeviceProperties properties; vkGetPhysicalDeviceProperties(gpu.physical, &properties);
    VkPhysicalDeviceVulkan13Features features = {.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_FEATURES};
    VkPhysicalDeviceFeatures2 f = {.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2, .pNext = &features};
    vkGetPhysicalDeviceFeatures2(gpu.physical, &f);
    if (properties.apiVersion < VK_API_VERSION_1_3 || !features.dynamicRendering) { puts("Vulkan 1.3 dynamic rendering unavailable"); exit(77); }
    uint32_t families = 0; vkGetPhysicalDeviceQueueFamilyProperties(gpu.physical, &families, NULL);
    VkQueueFamilyProperties *q = calloc(families, sizeof *q); assert(q);
    vkGetPhysicalDeviceQueueFamilyProperties(gpu.physical, &families, q);
    gpu.family = families;
    for (uint32_t i = 0; i < families; i++) if (q[i].queueFlags & VK_QUEUE_GRAPHICS_BIT) { gpu.family = i; break; }
    free(q); if (gpu.family == families) { puts("Graphics queue unavailable"); exit(77); }
    float priority = 1;
    VkDeviceQueueCreateInfo queue = {.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, .queueFamilyIndex = gpu.family, .queueCount = 1, .pQueuePriorities = &priority};
    features = (VkPhysicalDeviceVulkan13Features){.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_FEATURES, .dynamicRendering = VK_TRUE};
    VkDeviceCreateInfo device = {.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, .pNext = &features, .queueCreateInfoCount = 1, .pQueueCreateInfos = &queue};
    CHECK(vkCreateDevice(gpu.physical, &device, NULL, &gpu.device));
    vkGetDeviceQueue(gpu.device, gpu.family, 0, &gpu.queue); vkGetPhysicalDeviceMemoryProperties(gpu.physical, &gpu.memory);
    printf("Offscreen device: %s; driver=%u; API=%u.%u.%u; inheritedQueries disabled; no validation layer installed by fixture\n",
        properties.deviceName, properties.driverVersion, VK_VERSION_MAJOR(properties.apiVersion), VK_VERSION_MINOR(properties.apiVersion), VK_VERSION_PATCH(properties.apiVersion));
    gpu.stride = properties.limits.minUniformBufferOffsetAlignment;
    if (gpu.stride < properties.limits.minStorageBufferOffsetAlignment) gpu.stride = properties.limits.minStorageBufferOffsetAlignment;
    if (gpu.stride < 32) gpu.stride = 32;
    gpu.data_bytes = (DRAWS + 4) * gpu.stride;
    buffer_create(gpu.data_bytes, VK_BUFFER_USAGE_UNIFORM_BUFFER_BIT | VK_BUFFER_USAGE_STORAGE_BUFFER_BIT |
        VK_BUFFER_USAGE_VERTEX_BUFFER_BIT | VK_BUFFER_USAGE_INDEX_BUFFER_BIT, &gpu.data, &gpu.data_memory, &gpu.mapped_data);
    memset(gpu.mapped_data, 0, gpu.data_bytes);
    float vertices[] = {-1, -1, 3, -1, -1, 3}, white[] = {1, 1, 1, 1}; uint32_t indices[] = {0, 1, 2};
    memcpy(gpu.mapped_data, vertices, sizeof vertices);
    memcpy((char *)gpu.mapped_data + gpu.stride, indices, sizeof indices);
    memcpy((char *)gpu.mapped_data + 3 * gpu.stride, white, sizeof white);
    for (unsigned i = 0; i < DRAWS; i++) {
        float color[4] = {i % 3 == 0, i % 3 == 1, i % 3 == 2, 1};
        memcpy((char *)gpu.mapped_data + (4 + i) * gpu.stride, color, sizeof color);
    }
    buffer_create(WIDTH * HEIGHT * 4, VK_BUFFER_USAGE_TRANSFER_DST_BIT, &gpu.readback, &gpu.readback_memory, &gpu.mapped_readback);
    image_create(WIDTH, HEIGHT, VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT, &gpu.target, &gpu.target_memory, &gpu.target_view);
    image_create(1, 1, VK_IMAGE_USAGE_SAMPLED_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT, &gpu.texture, &gpu.texture_memory, &gpu.texture_view);
    VkSamplerCreateInfo sampler = {.sType = VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO, .maxLod = 1};
    CHECK(vkCreateSampler(gpu.device, &sampler, NULL, &gpu.sampler));
    pipeline_create();
    VkFenceCreateInfo fence = {.sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO}; CHECK(vkCreateFence(gpu.device, &fence, NULL, &gpu.fence));
    VkCommandBuffer cb = allocate_command(thread_pool(), VK_COMMAND_BUFFER_LEVEL_PRIMARY);
    VkCommandBufferBeginInfo begin = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, .flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};
    CHECK(vkBeginCommandBuffer(cb, &begin));
    barrier(cb, gpu.texture, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_GENERAL,
        VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT, 0, VK_ACCESS_TRANSFER_WRITE_BIT);
    VkClearColorValue clear = {.float32 = {1, 1, 1, 1}}; VkImageSubresourceRange range = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
    vkCmdClearColorImage(cb, gpu.texture, VK_IMAGE_LAYOUT_GENERAL, &clear, 1, &range);
    barrier(cb, gpu.texture, VK_IMAGE_LAYOUT_GENERAL, VK_IMAGE_LAYOUT_GENERAL,
        VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT, VK_ACCESS_TRANSFER_WRITE_BIT, VK_ACCESS_SHADER_READ_BIT);
    CHECK(vkEndCommandBuffer(cb)); submit_wait(cb, NULL);
    queues[0] = jobq_create(2); queues[1] = jobq_create(4);
}

static double frame(unsigned mode, uint64_t sequence) {
    uint64_t start = plat_now_ns();
    reset_pools();
    Pool *p = thread_pool();
    VkCommandBuffer cb = allocate_command(p, VK_COMMAND_BUFFER_LEVEL_PRIMARY);
    VkCommandBufferBeginInfo begin = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, .flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};
    CHECK(vkBeginCommandBuffer(cb, &begin));
    Mk8DpPass pass = {.id = 1, .sequence = sequence, .generation = 1, .draws = DRAWS, .color_count = 1,
        .color = {VK_FORMAT_R8G8B8A8_UNORM}, .samples = VK_SAMPLE_COUNT_1_BIT, .whole_pass = true};
    Mk8DpBatch batch;
    if (mode) {
        unsigned workers = mode == 1 ? 1 : mode == 2 ? 2 : 4;
        Mk8DpPacket *packets = packets_make(pass);
        Work work[4] = {0}; CHECK(mk8_dp_batch(&batch, &pass, workers));
        for (unsigned i = 0; i < workers; i++) {
            work[i].packets = packets; work[i].pass = pass; work[i].part = i; work[i].parts = workers;
            if (mode == 1) record_work(&work[i]);
            else jobq_submit(queues[mode - 2], &work[i].job, record_work, &work[i]);
        }
        for (unsigned n = workers; n; n--) {
            if (mode != 1) wait_only(&work[n - 1].job);
            CHECK(mk8_dp_accept(&batch, n - 1, &work[n - 1].worker, mode == 1 || atomic_load(&work[n - 1].job.state) == JOB_DONE));
        }
        build_drain(); CHECK(mk8_dp_join(&batch));
        free(packets); // CPU values are no longer read; Vulkan resources remain fixture-owned.
    }
    barrier(cb, gpu.target, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
        VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT, 0, VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT);
    VkRenderingAttachmentInfo attachment = {.sType = VK_STRUCTURE_TYPE_RENDERING_ATTACHMENT_INFO,
        .imageView = gpu.target_view, .imageLayout = VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
        .loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR, .storeOp = VK_ATTACHMENT_STORE_OP_STORE};
    VkRenderingInfo rendering = {.sType = VK_STRUCTURE_TYPE_RENDERING_INFO,
        .flags = mode ? VK_RENDERING_CONTENTS_SECONDARY_COMMAND_BUFFERS_BIT : 0,
        .renderArea = {{0, 0}, {WIDTH, HEIGHT}}, .layerCount = 1, .colorAttachmentCount = 1, .pColorAttachments = &attachment};
    vkCmdBeginRendering(cb, &rendering);
    if (mode) CHECK(mk8_dp_execute(&batch, cb, &pass, rendering.flags));
    else for (unsigned i = 0; i < DRAWS; i++) { Raw r = raw_draw(pass, i); serial_draw(gpu.device, cb, p->descriptors, &r); }
    vkCmdEndRendering(cb);
    barrier(cb, gpu.target, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
        VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT,
        VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT, VK_ACCESS_TRANSFER_READ_BIT);
    VkBufferImageCopy copy = {.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}, .imageExtent = {WIDTH, HEIGHT, 1}};
    vkCmdCopyImageToBuffer(cb, gpu.target, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, gpu.readback, 1, &copy);
    VkBufferMemoryBarrier host = {.sType = VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER, .srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT,
        .dstAccessMask = VK_ACCESS_HOST_READ_BIT, .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
        .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED, .buffer = gpu.readback, .size = VK_WHOLE_SIZE};
    vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_HOST_BIT, 0, 0, NULL, 1, &host, 0, NULL);
    CHECK(vkEndCommandBuffer(cb));
    double elapsed = (plat_now_ns() - start) / 1e6;
    submit_wait(cb, mode ? &batch : NULL);
    const uint8_t *pixels = gpu.mapped_readback;
    for (unsigned i = 0; i < WIDTH * HEIGHT; i++) {
        for (unsigned c = 0; c < 3; c++) assert(pixels[4 * i + c] == ((DRAWS - 1) % 3 == c ? 255 : 0));
        assert(pixels[4 * i + 3] == 255);
    }
    return elapsed;
}
static int compare_double(const void *a, const void *b) { double x = *(const double *)a, y = *(const double *)b; return (x > y) - (x < y); }
static void gpu_destroy(void) {
    assert(gpu.retired); build_drain(); CHECK(vkDeviceWaitIdle(gpu.device));
    for (unsigned i = 0; i < pool_count; i++) {
        vkDestroyDescriptorPool(gpu.device, pools[i]->descriptors, NULL); vkDestroyCommandPool(gpu.device, pools[i]->commands, NULL);
    }
    vkDestroyFence(gpu.device, gpu.fence, NULL); vkDestroyPipeline(gpu.device, gpu.pipeline, NULL);
    vkDestroyPipelineLayout(gpu.device, gpu.layout, NULL);
    for (unsigned i = 0; i < 2; i++) vkDestroyDescriptorSetLayout(gpu.device, gpu.sets[i], NULL);
    vkDestroySampler(gpu.device, gpu.sampler, NULL);
    vkDestroyImageView(gpu.device, gpu.target_view, NULL); vkDestroyImageView(gpu.device, gpu.texture_view, NULL);
    vkDestroyImage(gpu.device, gpu.target, NULL); vkDestroyImage(gpu.device, gpu.texture, NULL);
    vkFreeMemory(gpu.device, gpu.target_memory, NULL); vkFreeMemory(gpu.device, gpu.texture_memory, NULL);
    vkUnmapMemory(gpu.device, gpu.data_memory); vkUnmapMemory(gpu.device, gpu.readback_memory);
    vkDestroyBuffer(gpu.device, gpu.data, NULL); vkDestroyBuffer(gpu.device, gpu.readback, NULL);
    vkFreeMemory(gpu.device, gpu.data_memory, NULL); vkFreeMemory(gpu.device, gpu.readback_memory, NULL);
    vkDestroyDevice(gpu.device, NULL); vkDestroyInstance(gpu.instance, NULL);
}
int main(void) {
    gpu_init();
    double times[4][SAMPLES]; uint64_t sequence = 1;
    for (unsigned round = 0; round < SAMPLES + 2; round++) for (unsigned i = 0; i < 4; i++) {
        unsigned mode = (round + i) % 4;
        double ms = frame(mode, sequence++);
        if (round >= 2) times[mode][round - 2] = ms;
    }
    const char *names[] = {"direct serial", "packet serial", "packet 2 workers", "packet 4 workers"};
    for (unsigned i = 0; i < 4; i++) {
        qsort(times[i], SAMPLES, sizeof(double), compare_double);
        printf("%s: median %.3f ms, range %.3f..%.3f ms (%d draws, %d samples)\n", names[i], times[i][SAMPLES / 2], times[i][0], times[i][SAMPLES - 1], DRAWS, SAMPLES);
    }
    for (unsigned i = 2; i < 4; i++) printf("%s / direct = %.3fx; >=10%% recording speed gate: %s\n", names[i],
        times[i][SAMPLES / 2] / times[0][SAMPLES / 2], times[i][SAMPLES / 2] <= times[0][SAMPLES / 2] * 0.9 ? "PASS" : "FAIL");
    puts("All offscreen pixels match ordered serial output. CPU recording includes construction, allocation, pool resets, enqueue, joins and free; excludes pipeline setup, submit/GPU wait/readback checking. Not a gameplay/GPU speedup.");
    gpu_destroy(); return 0;
}
#endif
