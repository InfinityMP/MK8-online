// Proof only. Command semantics: SMM2Recomp exec.c stage_set and draw_, GPL-3.0-or-later.
#ifndef MK8_DRAW_PACKETS_PROOF
#error "Resolved draw packets are not a gameplay integration"
#endif
#ifndef MK8_DRAW_PACKETS_INC
#define MK8_DRAW_PACKETS_INC
#include <vulkan/vulkan.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <math.h>

#define MK8_DP_DESCRIPTORS 96
#define MK8_DP_VERTICES 17
#define MK8_DP_PARTS 64
#define MK8_DP_DRAWS 4096
#define MK8_DP_INVALID VK_ERROR_VALIDATION_FAILED_EXT

enum {
    MK8_DP_QUERY = 1, MK8_DP_FEEDBACK = 2, MK8_DP_STORES = 4,
    MK8_DP_COMPUTE = 8, MK8_DP_UPLOADS = 16, MK8_DP_MUTATION = 32
};

// A fixture-owned epoch, NOT a resource pin. Every referenced object/content must outlive completion.
typedef struct {
    uint64_t id, sequence, generation;
    uint32_t draws, hazards, color_count, view_mask;
    VkFormat color[8], depth, stencil;
    VkSampleCountFlagBits samples;
    bool whole_pass;
} Mk8DpPass;

typedef struct {
    uint64_t generation;
    uint32_t set, binding;
    VkDescriptorType type;
    union { VkDescriptorBufferInfo buffer; VkDescriptorImageInfo image; } value;
} Mk8DpDescriptor;

typedef struct {
    uint64_t generation;
    VkBuffer buffer;
    VkDeviceSize offset;
    uint32_t binding;
} Mk8DpVertex;

typedef struct {
    VkViewport viewport;
    VkRect2D scissor;
    float blend[4], bias[3]; // constant, clamp, slope (already resolved from NVN's order)
    VkBool32 depth_test, depth_write, stencil_test, bias_enable, restart;
    VkCompareOp depth_compare;
    VkStencilOpState stencil[2];
    VkCullModeFlags cull;
    VkFrontFace front;
    VkPrimitiveTopology topology;
} Mk8DpDynamic;

typedef struct {
    uint64_t generation;
    VkPipeline pipeline;
    VkPipelineLayout layout;
    VkDescriptorSetLayout sets[3];
    uint32_t set_count, hazards, vertex_mask;
    Mk8DpDynamic dynamic;
    VkBuffer index_buffer;
    VkDeviceSize index_offset, index_bytes;
    VkIndexType index_type;
    uint32_t count, instances, first, first_instance;
    int32_t vertex_offset;
    bool indexed, pipeline_ready;
} Mk8DpDraw;

typedef struct {
    Mk8DpPass pass;
    Mk8DpDraw draw;
    uint32_t ordinal, descriptor_count, vertex_count;
    Mk8DpDescriptor descriptors[MK8_DP_DESCRIPTORS];
    Mk8DpVertex vertices[MK8_DP_VERTICES];
} Mk8DpPacket;

typedef struct {
    Mk8DpPass pass;
    VkDevice device;
    VkCommandBuffer command;
    VkDescriptorPool descriptors;
    uint32_t first, count, emitted;
    VkResult result;
    bool begun, ended;
} Mk8DpWorker;

// Coordinator-only; accept a worker only AFTER its BuildJob has reached JOB_DONE.
typedef struct {
    Mk8DpPass pass;
    uint32_t parts;
    VkCommandBuffer commands[MK8_DP_PARTS];
    bool joined, consumed, submitted, retired;
} Mk8DpBatch;

static bool mk8_dp_pass_valid(const Mk8DpPass *p) {
    return p && p->id && p->sequence && p->generation && p->whole_pass && !p->hazards &&
        p->draws && p->draws <= MK8_DP_DRAWS && p->color_count <= 8 &&
        p->samples && (uint32_t)p->samples <= VK_SAMPLE_COUNT_64_BIT &&
        !((uint32_t)p->samples & ((uint32_t)p->samples - 1));
}

static bool mk8_dp_same_pass(const Mk8DpPass *a, const Mk8DpPass *b) {
    return mk8_dp_pass_valid(a) && mk8_dp_pass_valid(b) && a->id == b->id &&
        a->sequence == b->sequence && a->generation == b->generation && a->draws == b->draws &&
        a->color_count == b->color_count && a->view_mask == b->view_mask &&
        a->depth == b->depth && a->stencil == b->stencil && a->samples == b->samples &&
        !memcmp(a->color, b->color, a->color_count * sizeof a->color[0]);
}

static VkResult mk8_dp_validate(const Mk8DpPacket *p) {
    if (!p || !mk8_dp_pass_valid(&p->pass) || p->ordinal >= p->pass.draws ||
        p->descriptor_count > MK8_DP_DESCRIPTORS || p->vertex_count > MK8_DP_VERTICES)
        return MK8_DP_INVALID;
    const Mk8DpDraw *d = &p->draw;
    if (d->generation != p->pass.generation || d->hazards || !d->pipeline_ready || !d->pipeline || !d->layout ||
        d->set_count < 2 || d->set_count > 3 || !d->count || !d->instances ||
        (uint64_t)d->first_instance + d->instances > (uint64_t)UINT32_MAX + 1 ||
        (d->vertex_mask >> MK8_DP_VERTICES)) return MK8_DP_INVALID;
    for (uint32_t s = 0; s < d->set_count; s++) if (!d->sets[s]) return MK8_DP_INVALID;
    const Mk8DpDynamic *v = &d->dynamic;
    if (!isfinite(v->viewport.x) || !isfinite(v->viewport.y) || !isfinite(v->viewport.width) ||
        !isfinite(v->viewport.height) || v->viewport.width <= 0 || v->viewport.height == 0 ||
        !(v->viewport.minDepth >= 0 && v->viewport.minDepth <= 1) ||
        !(v->viewport.maxDepth >= 0 && v->viewport.maxDepth <= 1) ||
        v->scissor.offset.x < 0 || v->scissor.offset.y < 0 ||
        (uint64_t)v->scissor.offset.x + v->scissor.extent.width > INT32_MAX ||
        (uint64_t)v->scissor.offset.y + v->scissor.extent.height > INT32_MAX ||
        v->depth_test > 1 || v->depth_write > 1 || v->stencil_test > 1 || v->bias_enable > 1 || v->restart > 1 ||
        (v->depth_test && p->pass.depth == VK_FORMAT_UNDEFINED) ||
        (v->stencil_test && p->pass.stencil == VK_FORMAT_UNDEFINED) ||
        v->depth_compare > VK_COMPARE_OP_ALWAYS || v->cull > VK_CULL_MODE_FRONT_AND_BACK ||
        v->front > VK_FRONT_FACE_CLOCKWISE || v->topology > VK_PRIMITIVE_TOPOLOGY_TRIANGLE_FAN ||
        (v->restart && v->topology != VK_PRIMITIVE_TOPOLOGY_LINE_STRIP &&
         v->topology != VK_PRIMITIVE_TOPOLOGY_TRIANGLE_STRIP)) return MK8_DP_INVALID;
    for (uint32_t i = 0; i < 4; i++) if (!isfinite(v->blend[i])) return MK8_DP_INVALID;
    for (uint32_t i = 0; i < 3; i++) if (!isfinite(v->bias[i])) return MK8_DP_INVALID;
    for (uint32_t i = 0; i < 2; i++) {
        const VkStencilOpState *s = &v->stencil[i];
        if (s->failOp > VK_STENCIL_OP_DECREMENT_AND_WRAP || s->passOp > VK_STENCIL_OP_DECREMENT_AND_WRAP ||
            s->depthFailOp > VK_STENCIL_OP_DECREMENT_AND_WRAP || s->compareOp > VK_COMPARE_OP_ALWAYS)
            return MK8_DP_INVALID;
    }
    if (d->indexed) {
        uint32_t size = d->index_type == VK_INDEX_TYPE_UINT16 ? 2 : d->index_type == VK_INDEX_TYPE_UINT32 ? 4 : 0;
        if (!size || !d->index_buffer || d->first || d->index_offset % size ||
            d->index_offset > d->index_bytes || (uint64_t)d->count * size > d->index_bytes - d->index_offset)
            return MK8_DP_INVALID;
    } else if (d->vertex_offset || (uint64_t)d->first + d->count > (uint64_t)UINT32_MAX + 1) return MK8_DP_INVALID;
    uint32_t mask = 0;
    for (uint32_t i = 0; i < p->vertex_count; i++) {
        const Mk8DpVertex *b = &p->vertices[i];
        if (b->generation != p->pass.generation || !b->buffer || b->binding >= MK8_DP_VERTICES ||
            (mask & (1u << b->binding))) return MK8_DP_INVALID;
        mask |= 1u << b->binding;
    }
    if (mask != d->vertex_mask) return MK8_DP_INVALID;
    for (uint32_t i = 0; i < p->descriptor_count; i++) {
        const Mk8DpDescriptor *b = &p->descriptors[i];
        if (b->generation != p->pass.generation || b->set >= d->set_count) return MK8_DP_INVALID;
        for (uint32_t j = 0; j < i; j++)
            if (p->descriptors[j].set == b->set && p->descriptors[j].binding == b->binding) return MK8_DP_INVALID;
        if (b->type == VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER) {
            if (!b->value.image.sampler || !b->value.image.imageView ||
                b->value.image.imageLayout != VK_IMAGE_LAYOUT_GENERAL) return MK8_DP_INVALID;
        } else if (b->type == VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER || b->type == VK_DESCRIPTOR_TYPE_STORAGE_BUFFER) {
            const VkDescriptorBufferInfo *bi = &b->value.buffer;
            if (!bi->buffer || !bi->range || bi->range == VK_WHOLE_SIZE || bi->range > UINT64_MAX - bi->offset)
                return MK8_DP_INVALID;
        } else return MK8_DP_INVALID;
    }
    return VK_SUCCESS;
}

static VkResult mk8_dp_make(Mk8DpPacket *out, const Mk8DpPass *pass, uint32_t ordinal,
                            const Mk8DpDraw *draw, uint32_t nd, const Mk8DpDescriptor *descriptors,
                            uint32_t nv, const Mk8DpVertex *vertices) {
    if (!out || !pass || !draw || nd > MK8_DP_DESCRIPTORS || nv > MK8_DP_VERTICES ||
        (nd && !descriptors) || (nv && !vertices)) {
        if (out) memset(out, 0, sizeof *out);
        return MK8_DP_INVALID;
    }
    *out = (Mk8DpPacket){.pass = *pass, .draw = *draw, .ordinal = ordinal, .descriptor_count = nd, .vertex_count = nv};
    if (nd) memcpy(out->descriptors, descriptors, nd * sizeof *descriptors);
    if (nv) memcpy(out->vertices, vertices, nv * sizeof *vertices);
    VkResult r = mk8_dp_validate(out);
    if (r != VK_SUCCESS) memset(out, 0, sizeof *out);
    return r;
}

static VkResult mk8_dp_begin(Mk8DpWorker *w, VkDevice device, VkCommandBuffer command,
                             VkDescriptorPool pool, const Mk8DpPass *pass, uint32_t first, uint32_t count) {
    if (!w || !device || !command || !pool || !mk8_dp_pass_valid(pass) || !count ||
        first >= pass->draws || count > pass->draws - first) return MK8_DP_INVALID;
    *w = (Mk8DpWorker){.pass = *pass, .device = device, .command = command, .descriptors = pool,
                       .first = first, .count = count};
    VkCommandBufferInheritanceRenderingInfo rendering = {
        .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_INHERITANCE_RENDERING_INFO,
        .viewMask = pass->view_mask, .colorAttachmentCount = pass->color_count, .pColorAttachmentFormats = pass->color,
        .depthAttachmentFormat = pass->depth, .stencilAttachmentFormat = pass->stencil, .rasterizationSamples = pass->samples};
    VkCommandBufferInheritanceInfo inheritance = {
        .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_INHERITANCE_INFO, .pNext = &rendering,
        .occlusionQueryEnable = VK_FALSE};
    VkCommandBufferBeginInfo begin = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,
        .flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT | VK_COMMAND_BUFFER_USAGE_RENDER_PASS_CONTINUE_BIT,
        .pInheritanceInfo = &inheritance};
    w->result = vkBeginCommandBuffer(command, &begin);
    w->begun = w->result == VK_SUCCESS;
    return w->result;
}

static VkResult mk8_dp_stage(Mk8DpWorker *w, const Mk8DpPacket *p, uint32_t stage, VkDescriptorSet *set) {
    VkDescriptorSetAllocateInfo a = {.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
        .descriptorPool = w->descriptors, .descriptorSetCount = 1, .pSetLayouts = &p->draw.sets[stage]};
    VkResult r = vkAllocateDescriptorSets(w->device, &a, set);
    if (r != VK_SUCCESS) return r;
    VkWriteDescriptorSet writes[MK8_DP_DESCRIPTORS];
    uint32_t n = 0;
    for (uint32_t i = 0; i < p->descriptor_count; i++) {
        const Mk8DpDescriptor *d = &p->descriptors[i];
        if (d->set != stage) continue;
        writes[n] = (VkWriteDescriptorSet){.sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,
            .dstSet = *set, .dstBinding = d->binding, .descriptorCount = 1, .descriptorType = d->type};
        if (d->type == VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER) writes[n].pImageInfo = &d->value.image;
        else writes[n].pBufferInfo = &d->value.buffer;
        n++;
    }
    if (n) vkUpdateDescriptorSets(w->device, n, writes, 0, NULL);
    return VK_SUCCESS;
}

static VkResult mk8_dp_emit(Mk8DpWorker *w, const Mk8DpPacket *p) {
    if (!w) return MK8_DP_INVALID;
    if (w->result != VK_SUCCESS) return w->result;
    if (!w->begun || w->ended || w->emitted >= w->count || mk8_dp_validate(p) != VK_SUCCESS ||
        !mk8_dp_same_pass(&w->pass, &p->pass) || p->ordinal != w->first + w->emitted)
        return w->result = MK8_DP_INVALID;
    VkCommandBuffer cb = w->command;
    const Mk8DpDraw *d = &p->draw;
    const Mk8DpDynamic *v = &d->dynamic;
    vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, d->pipeline);
    vkCmdSetDepthTestEnable(cb, v->depth_test);
    vkCmdSetDepthWriteEnable(cb, v->depth_write);
    vkCmdSetDepthCompareOp(cb, v->depth_compare);
    vkCmdSetStencilTestEnable(cb, v->stencil_test);
    for (uint32_t f = 0; f < 2; f++) {
        const VkStencilOpState *s = &v->stencil[f];
        VkStencilFaceFlags face = f ? VK_STENCIL_FACE_BACK_BIT : VK_STENCIL_FACE_FRONT_BIT;
        vkCmdSetStencilOp(cb, face, s->failOp, s->passOp, s->depthFailOp, s->compareOp);
        vkCmdSetStencilCompareMask(cb, face, s->compareMask);
        vkCmdSetStencilWriteMask(cb, face, s->writeMask);
        vkCmdSetStencilReference(cb, face, s->reference);
    }
    vkCmdSetBlendConstants(cb, v->blend);
    vkCmdSetCullMode(cb, v->cull);
    vkCmdSetFrontFace(cb, v->front);
    vkCmdSetPrimitiveTopology(cb, v->topology);
    vkCmdSetPrimitiveRestartEnable(cb, v->restart);
    vkCmdSetDepthBiasEnable(cb, v->bias_enable);
    vkCmdSetDepthBias(cb, v->bias[0], v->bias[1], v->bias[2]);
    VkDescriptorSet sets[3];
    w->result = mk8_dp_stage(w, p, 0, &sets[0]);
    if (w->result != VK_SUCCESS) return w->result;
    vkCmdSetViewport(cb, 0, 1, &v->viewport);
    vkCmdSetScissor(cb, 0, 1, &v->scissor);
    for (uint32_t s = 1; s < d->set_count; s++) {
        w->result = mk8_dp_stage(w, p, s, &sets[s]);
        if (w->result != VK_SUCCESS) return w->result;
    }
    vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, d->layout, 0, d->set_count, sets, 0, NULL);
    if (d->indexed) vkCmdBindIndexBuffer(cb, d->index_buffer, d->index_offset, d->index_type);
    for (uint32_t i = 0; i < p->vertex_count; i++) {
        const Mk8DpVertex *b = &p->vertices[i];
        vkCmdBindVertexBuffers(cb, b->binding, 1, &b->buffer, &b->offset);
    }
    if (d->indexed) vkCmdDrawIndexed(cb, d->count, d->instances, 0, d->vertex_offset, d->first_instance);
    else vkCmdDraw(cb, d->count, d->instances, d->first, d->first_instance);
    w->emitted++;
    return VK_SUCCESS;
}

static VkResult mk8_dp_end(Mk8DpWorker *w) {
    if (!w) return MK8_DP_INVALID;
    if (w->result != VK_SUCCESS) return w->result;
    if (!w->begun || w->ended || w->emitted != w->count) return w->result = MK8_DP_INVALID;
    w->result = vkEndCommandBuffer(w->command);
    w->ended = w->result == VK_SUCCESS;
    return w->result;
}

static VkResult mk8_dp_batch(Mk8DpBatch *b, const Mk8DpPass *pass, uint32_t parts) {
    if (!b || !mk8_dp_pass_valid(pass) || !parts || parts > MK8_DP_PARTS || parts > pass->draws) return MK8_DP_INVALID;
    *b = (Mk8DpBatch){.pass = *pass, .parts = parts};
    return VK_SUCCESS;
}

static VkResult mk8_dp_accept(Mk8DpBatch *b, uint32_t part, const Mk8DpWorker *w, bool recording_complete) {
    if (!recording_complete || !b || !w || b->joined || !b->parts || b->parts > MK8_DP_PARTS ||
        part >= b->parts || b->commands[part] || !mk8_dp_same_pass(&b->pass, &w->pass))
        return MK8_DP_INVALID;
    if (w->result != VK_SUCCESS) return w->result;
    uint32_t first = b->pass.draws * part / b->parts, end = b->pass.draws * (part + 1) / b->parts;
    if (!w->ended || w->first != first || w->count != end - first || w->emitted != w->count || !w->command)
        return MK8_DP_INVALID;
    for (uint32_t i = 0; i < b->parts; i++) if (b->commands[i] == w->command) return MK8_DP_INVALID;
    b->commands[part] = w->command;
    return VK_SUCCESS;
}

static VkResult mk8_dp_join(Mk8DpBatch *b) {
    if (!b || b->joined || !b->parts || b->parts > MK8_DP_PARTS ||
        !mk8_dp_pass_valid(&b->pass) || b->parts > b->pass.draws) return MK8_DP_INVALID;
    for (uint32_t i = 0; i < b->parts; i++) if (!b->commands[i]) return MK8_DP_INVALID;
    b->joined = true;
    return VK_SUCCESS;
}

static VkResult mk8_dp_execute(Mk8DpBatch *b, VkCommandBuffer primary, const Mk8DpPass *active, VkRenderingFlags flags) {
    if (!b || !primary || !b->joined || b->consumed || !b->parts || b->parts > MK8_DP_PARTS ||
        !mk8_dp_same_pass(&b->pass, active) ||
        flags != VK_RENDERING_CONTENTS_SECONDARY_COMMAND_BUFFERS_BIT) return MK8_DP_INVALID;
    vkCmdExecuteCommands(primary, b->parts, b->commands);
    b->consumed = true;
    return VK_SUCCESS;
}

static VkResult mk8_dp_submitted(Mk8DpBatch *b, VkResult result) {
    if (!b || !b->consumed || b->submitted) return MK8_DP_INVALID;
    if (result != VK_SUCCESS) return result;
    b->submitted = true;
    return VK_SUCCESS;
}

// Caller obtains completion from the ordered submission's fence, not from recording completion.
static VkResult mk8_dp_retire(Mk8DpBatch *b, const Mk8DpPass *owner, uint64_t completed_sequence) {
    if (!b || !b->joined || !b->submitted || b->retired || !mk8_dp_same_pass(&b->pass, owner) ||
        completed_sequence < b->pass.sequence) return MK8_DP_INVALID;
    b->retired = true; // Only now may the fixture reset pools or release this epoch's resources.
    return VK_SUCCESS;
}
#endif
