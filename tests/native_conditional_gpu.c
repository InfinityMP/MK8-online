// toolchain/conditional_gpu.py: an occlusion query result copied into a predicate buffer decides draws on the GPU
// with NVN's two modes (0 = render if no samples passed -> inverted, 1 = render if samples passed -> normal).
// Four pixels: {visible query, occluded query} x {mode 1, mode 0}; each pixel is drawn only under its predicate.
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan.h>

#define CHECK(x) do { VkResult r_ = (x); if (r_ != VK_SUCCESS) { fprintf(stderr, "%s: %d\n", #x, r_); return 2; } } while (0)

// Hand-assembled SPIR-V: gl_Position = location 0 input; fragment colour 1.0 (no shader compiler needed).
static const uint32_t vs_spv[] = {0x07230203, 0x00010000, 0x00000000, 0x0000000e, 0x00000000, 0x00020011, 0x00000001, 0x0003000e, 0x00000000, 0x00000001, 0x0007000f, 0x00000000, 0x00000001, 0x6e69616d, 0x00000000, 0x00000008, 0x00000009, 0x00040047, 0x00000008, 0x0000001e, 0x00000000, 0x00040047, 0x00000009, 0x0000000b, 0x00000000, 0x00020013, 0x00000002, 0x00030021, 0x00000003, 0x00000002, 0x00030016, 0x00000004, 0x00000020, 0x00040017, 0x00000005, 0x00000004, 0x00000004, 0x00040020, 0x00000006, 0x00000001, 0x00000005, 0x00040020, 0x00000007, 0x00000003, 0x00000005, 0x0004003b, 0x00000006, 0x00000008, 0x00000001, 0x0004003b, 0x00000007, 0x00000009, 0x00000003, 0x00050036, 0x00000002, 0x00000001, 0x00000000, 0x00000003, 0x000200f8, 0x0000000a, 0x0004003d, 0x00000005, 0x0000000b, 0x00000008, 0x0003003e, 0x00000009, 0x0000000b, 0x000100fd, 0x00010038};
static const uint32_t fs_spv[] = {0x07230203, 0x00010000, 0x00000000, 0x0000000e, 0x00000000, 0x00020011, 0x00000001, 0x0003000e, 0x00000000, 0x00000001, 0x0006000f, 0x00000004, 0x00000001, 0x6e69616d, 0x00000000, 0x00000009, 0x00030010, 0x00000001, 0x00000007, 0x00040047, 0x00000009, 0x0000001e, 0x00000000, 0x00020013, 0x00000002, 0x00030021, 0x00000003, 0x00000002, 0x00030016, 0x00000004, 0x00000020, 0x00040017, 0x00000005, 0x00000004, 0x00000004, 0x00040020, 0x00000007, 0x00000003, 0x00000005, 0x0004003b, 0x00000007, 0x00000009, 0x00000003, 0x0004002b, 0x00000004, 0x0000000c, 0x3f800000, 0x0007002c, 0x00000005, 0x0000000d, 0x0000000c, 0x0000000c, 0x0000000c, 0x0000000c, 0x00050036, 0x00000002, 0x00000001, 0x00000000, 0x00000003, 0x000200f8, 0x0000000a, 0x0003003e, 0x00000009, 0x0000000d, 0x000100fd, 0x00010038};

static VkDevice dev;
static VkPhysicalDevice phys;

static uint32_t mem_type(uint32_t bits, VkMemoryPropertyFlags want) {
    VkPhysicalDeviceMemoryProperties mp;
    vkGetPhysicalDeviceMemoryProperties(phys, &mp);
    for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
        if ((bits & (1u << i)) && (mp.memoryTypes[i].propertyFlags & want) == want) return i;
    return 0;
}

static VkDeviceMemory bind(VkMemoryRequirements rq, VkMemoryPropertyFlags want) {
    VkMemoryAllocateInfo ai = {.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, .allocationSize = rq.size,
                               .memoryTypeIndex = mem_type(rq.memoryTypeBits, want)};
    VkDeviceMemory m;
    if (vkAllocateMemory(dev, &ai, NULL, &m) != VK_SUCCESS) exit(2);
    return m;
}

static VkShaderModule shader(const uint32_t *code, size_t size) {
    VkShaderModuleCreateInfo ci = {.sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, .codeSize = size, .pCode = code};
    VkShaderModule m;
    if (vkCreateShaderModule(dev, &ci, NULL, &m) != VK_SUCCESS) exit(2);
    return m;
}

static VkPipeline pipeline(VkShaderModule vs, VkShaderModule fs, VkPipelineLayout layout, bool depth_test, bool color) {
    VkPipelineShaderStageCreateInfo st[2] = {
        {.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_VERTEX_BIT, .module = vs, .pName = "main"},
        {.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_FRAGMENT_BIT, .module = fs, .pName = "main"}};
    VkVertexInputBindingDescription vb = {0, 16, VK_VERTEX_INPUT_RATE_VERTEX};
    VkVertexInputAttributeDescription va = {0, 0, VK_FORMAT_R32G32B32A32_SFLOAT, 0};
    VkPipelineVertexInputStateCreateInfo vi = {.sType = VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO,
                                               .vertexBindingDescriptionCount = 1, .pVertexBindingDescriptions = &vb,
                                               .vertexAttributeDescriptionCount = 1, .pVertexAttributeDescriptions = &va};
    VkPipelineInputAssemblyStateCreateInfo ia = {.sType = VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,
                                                 .topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST};
    VkPipelineViewportStateCreateInfo vp = {.sType = VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO, .viewportCount = 1, .scissorCount = 1};
    VkPipelineRasterizationStateCreateInfo rs = {.sType = VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO,
                                                 .polygonMode = VK_POLYGON_MODE_FILL, .lineWidth = 1};
    VkPipelineMultisampleStateCreateInfo ms = {.sType = VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,
                                               .rasterizationSamples = VK_SAMPLE_COUNT_1_BIT};
    VkPipelineDepthStencilStateCreateInfo ds = {.sType = VK_STRUCTURE_TYPE_PIPELINE_DEPTH_STENCIL_STATE_CREATE_INFO,
                                                .depthTestEnable = depth_test, .depthWriteEnable = depth_test, .depthCompareOp = VK_COMPARE_OP_LESS};
    VkPipelineColorBlendAttachmentState ba = {.colorWriteMask = color ? 0xF : 0};
    VkPipelineColorBlendStateCreateInfo cb = {.sType = VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO, .attachmentCount = 1, .pAttachments = &ba};
    VkDynamicState dyn[2] = {VK_DYNAMIC_STATE_VIEWPORT, VK_DYNAMIC_STATE_SCISSOR};
    VkPipelineDynamicStateCreateInfo dy = {.sType = VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO, .dynamicStateCount = 2, .pDynamicStates = dyn};
    VkFormat cf = VK_FORMAT_R8G8B8A8_UNORM;
    VkPipelineRenderingCreateInfo ri = {.sType = VK_STRUCTURE_TYPE_PIPELINE_RENDERING_CREATE_INFO, .colorAttachmentCount = 1,
                                        .pColorAttachmentFormats = &cf, .depthAttachmentFormat = VK_FORMAT_D32_SFLOAT};
    VkGraphicsPipelineCreateInfo pi = {.sType = VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO, .pNext = &ri, .stageCount = 2, .pStages = st,
                                       .pVertexInputState = &vi, .pInputAssemblyState = &ia, .pViewportState = &vp, .pRasterizationState = &rs,
                                       .pMultisampleState = &ms, .pDepthStencilState = &ds, .pColorBlendState = &cb, .pDynamicState = &dy,
                                       .layout = layout};
    VkPipeline p;
    if (vkCreateGraphicsPipelines(dev, VK_NULL_HANDLE, 1, &pi, NULL, &p) != VK_SUCCESS) exit(2);
    return p;
}

int main(void) {
    VkApplicationInfo app = {.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO, .apiVersion = VK_API_VERSION_1_3};
    VkInstanceCreateInfo ic = {.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &app};
    VkInstance inst;
    CHECK(vkCreateInstance(&ic, NULL, &inst));
    uint32_t n = 1;
    if (vkEnumeratePhysicalDevices(inst, &n, &phys) < 0 || !n) return 77;
    VkPhysicalDeviceConditionalRenderingFeaturesEXT crf = {.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_CONDITIONAL_RENDERING_FEATURES_EXT};
    VkPhysicalDeviceVulkan13Features f13 = {.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_FEATURES, .pNext = &crf};
    VkPhysicalDeviceFeatures2 f = {.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2, .pNext = &f13};
    vkGetPhysicalDeviceFeatures2(phys, &f);
    if (!crf.conditionalRendering || !f13.dynamicRendering || !f13.synchronization2) return 77;
    VkPhysicalDeviceFeatures2 want = {.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2, .pNext = &f13};
    f13 = (VkPhysicalDeviceVulkan13Features){.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_FEATURES, .pNext = &crf,
                                             .dynamicRendering = VK_TRUE, .synchronization2 = VK_TRUE};
    crf = (VkPhysicalDeviceConditionalRenderingFeaturesEXT){.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_CONDITIONAL_RENDERING_FEATURES_EXT,
                                                            .conditionalRendering = VK_TRUE};
    const char *ext = VK_EXT_CONDITIONAL_RENDERING_EXTENSION_NAME;
    float prio = 1;
    VkDeviceQueueCreateInfo qi = {.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, .queueFamilyIndex = 0, .queueCount = 1, .pQueuePriorities = &prio};
    VkDeviceCreateInfo dc = {.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, .pNext = &want, .queueCreateInfoCount = 1, .pQueueCreateInfos = &qi,
                             .enabledExtensionCount = 1, .ppEnabledExtensionNames = &ext};
    CHECK(vkCreateDevice(phys, &dc, NULL, &dev));
    PFN_vkCmdBeginConditionalRenderingEXT begin = (PFN_vkCmdBeginConditionalRenderingEXT)vkGetDeviceProcAddr(dev, "vkCmdBeginConditionalRenderingEXT");
    PFN_vkCmdEndConditionalRenderingEXT end = (PFN_vkCmdEndConditionalRenderingEXT)vkGetDeviceProcAddr(dev, "vkCmdEndConditionalRenderingEXT");
    if (!begin || !end) return 2;
    VkQueue queue;
    vkGetDeviceQueue(dev, 0, 0, &queue);

    // 4x1 colour + depth targets, a predicate buffer and a host-visible readback buffer.
    VkImageCreateInfo ci = {.sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO, .imageType = VK_IMAGE_TYPE_2D, .format = VK_FORMAT_R8G8B8A8_UNORM,
                            .extent = {4, 1, 1}, .mipLevels = 1, .arrayLayers = 1, .samples = VK_SAMPLE_COUNT_1_BIT,
                            .usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT};
    VkImage color, depth;
    CHECK(vkCreateImage(dev, &ci, NULL, &color));
    ci.format = VK_FORMAT_D32_SFLOAT;
    ci.usage = VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT;
    CHECK(vkCreateImage(dev, &ci, NULL, &depth));
    VkMemoryRequirements rq;
    vkGetImageMemoryRequirements(dev, color, &rq);
    CHECK(vkBindImageMemory(dev, color, bind(rq, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT), 0));
    vkGetImageMemoryRequirements(dev, depth, &rq);
    CHECK(vkBindImageMemory(dev, depth, bind(rq, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT), 0));
    VkImageViewCreateInfo vc = {.sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO, .image = color, .viewType = VK_IMAGE_VIEW_TYPE_2D,
                                .format = VK_FORMAT_R8G8B8A8_UNORM, .subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1}};
    VkImageView cview, dview;
    CHECK(vkCreateImageView(dev, &vc, NULL, &cview));
    vc.image = depth; vc.format = VK_FORMAT_D32_SFLOAT; vc.subresourceRange.aspectMask = VK_IMAGE_ASPECT_DEPTH_BIT;
    CHECK(vkCreateImageView(dev, &vc, NULL, &dview));
    VkBufferCreateInfo bc = {.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = 16,
                             .usage = VK_BUFFER_USAGE_TRANSFER_DST_BIT | VK_BUFFER_USAGE_TRANSFER_SRC_BIT | VK_BUFFER_USAGE_CONDITIONAL_RENDERING_BIT_EXT};
    VkBuffer pred, pred2, readback;
    CHECK(vkCreateBuffer(dev, &bc, NULL, &pred));
    vkGetBufferMemoryRequirements(dev, pred, &rq);
    CHECK(vkBindBufferMemory(dev, pred, bind(rq, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT), 0));
    CHECK(vkCreateBuffer(dev, &bc, NULL, &pred2));  // (the word carried into a later slot's buffer)
    vkGetBufferMemoryRequirements(dev, pred2, &rq);
    CHECK(vkBindBufferMemory(dev, pred2, bind(rq, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT), 0));
    bc.usage = VK_BUFFER_USAGE_TRANSFER_DST_BIT;
    CHECK(vkCreateBuffer(dev, &bc, NULL, &readback));
    vkGetBufferMemoryRequirements(dev, readback, &rq);
    VkDeviceMemory rmem = bind(rq, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
    CHECK(vkBindBufferMemory(dev, readback, rmem, 0));

    VkShaderModule vs = shader(vs_spv, sizeof vs_spv), fs = shader(fs_spv, sizeof fs_spv);
    // One triangle covering the target at depth 0.5.
    const float tri[12] = {-1, -1, 0.5f, 1, 3, -1, 0.5f, 1, -1, 3, 0.5f, 1};
    VkBufferCreateInfo vbc = {.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = sizeof tri, .usage = VK_BUFFER_USAGE_VERTEX_BUFFER_BIT};
    VkBuffer verts;
    CHECK(vkCreateBuffer(dev, &vbc, NULL, &verts));
    vkGetBufferMemoryRequirements(dev, verts, &rq);
    VkDeviceMemory vmem = bind(rq, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
    CHECK(vkBindBufferMemory(dev, verts, vmem, 0));
    void *vmap;
    CHECK(vkMapMemory(dev, vmem, 0, sizeof tri, 0, &vmap));
    memcpy(vmap, tri, sizeof tri);
    VkDeviceSize zero = 0;
    VkPipelineLayoutCreateInfo lc = {.sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    VkPipelineLayout layout;
    CHECK(vkCreatePipelineLayout(dev, &lc, NULL, &layout));
    VkPipeline probe = pipeline(vs, fs, layout, true, false), paint = pipeline(vs, fs, layout, false, true);

    VkCommandPoolCreateInfo pc = {.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO, .queueFamilyIndex = 0};
    VkCommandPool cpool;
    CHECK(vkCreateCommandPool(dev, &pc, NULL, &cpool));
    VkCommandBufferAllocateInfo ca = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, .commandPool = cpool,
                                      .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY, .commandBufferCount = 2};
    VkCommandBuffer cbs[2];
    CHECK(vkAllocateCommandBuffers(dev, &ca, cbs));
    VkQueryPoolCreateInfo qc = {.sType = VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO, .queryType = VK_QUERY_TYPE_OCCLUSION, .queryCount = 2};
    VkQueryPool qp;
    CHECK(vkCreateQueryPool(dev, &qc, NULL, &qp));

    VkCommandBufferBeginInfo bi = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    VkCommandBuffer cb = cbs[0];
    CHECK(vkBeginCommandBuffer(cb, &bi));
    vkCmdResetQueryPool(cb, qp, 0, 2);
    VkImageMemoryBarrier2 ib[2] = {
        {.sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER_2, .dstStageMask = VK_PIPELINE_STAGE_2_ALL_COMMANDS_BIT,
         .dstAccessMask = VK_ACCESS_2_MEMORY_WRITE_BIT | VK_ACCESS_2_MEMORY_READ_BIT, .newLayout = VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
         .image = color, .subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1}},
        {.sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER_2, .dstStageMask = VK_PIPELINE_STAGE_2_ALL_COMMANDS_BIT,
         .dstAccessMask = VK_ACCESS_2_MEMORY_WRITE_BIT | VK_ACCESS_2_MEMORY_READ_BIT, .newLayout = VK_IMAGE_LAYOUT_DEPTH_ATTACHMENT_OPTIMAL,
         .image = depth, .subresourceRange = {VK_IMAGE_ASPECT_DEPTH_BIT, 0, 1, 0, 1}}};
    VkDependencyInfo di = {.sType = VK_STRUCTURE_TYPE_DEPENDENCY_INFO, .imageMemoryBarrierCount = 2, .pImageMemoryBarriers = ib};
    vkCmdPipelineBarrier2(cb, &di);
    VkRenderingAttachmentInfo ca_ = {.sType = VK_STRUCTURE_TYPE_RENDERING_ATTACHMENT_INFO, .imageView = cview,
                                     .imageLayout = VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL, .loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR,
                                     .storeOp = VK_ATTACHMENT_STORE_OP_STORE};
    VkRenderingAttachmentInfo da = {.sType = VK_STRUCTURE_TYPE_RENDERING_ATTACHMENT_INFO, .imageView = dview,
                                    .imageLayout = VK_IMAGE_LAYOUT_DEPTH_ATTACHMENT_OPTIMAL, .loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR,
                                    .storeOp = VK_ATTACHMENT_STORE_OP_STORE, .clearValue.depthStencil = {1.0f, 0}};
    VkRenderingInfo ri = {.sType = VK_STRUCTURE_TYPE_RENDERING_INFO, .renderArea = {{0, 0}, {4, 1}}, .layerCount = 1,
                          .colorAttachmentCount = 1, .pColorAttachments = &ca_, .pDepthAttachment = &da};
    VkViewport vp = {0, 0, 4, 1, 0, 1};
    VkRect2D all = {{0, 0}, {4, 1}};
    // Query 0: depth 0.5 < cleared 1.0, samples pass. Query 1: same draw against depth now 0.5, LESS fails: none pass.
    // As the executor, the queries begin and end outside render passes.
    vkCmdBeginQuery(cb, qp, 0, VK_QUERY_CONTROL_PRECISE_BIT);
    vkCmdBeginRendering(cb, &ri);
    vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, probe);
    vkCmdBindVertexBuffers(cb, 0, 1, &verts, &zero);
    vkCmdSetViewport(cb, 0, 1, &vp);
    vkCmdSetScissor(cb, 0, 1, &all);
    vkCmdDraw(cb, 3, 1, 0, 0);
    vkCmdEndRendering(cb);
    vkCmdEndQuery(cb, qp, 0);
    ca_.loadOp = VK_ATTACHMENT_LOAD_OP_LOAD;
    da.loadOp = VK_ATTACHMENT_LOAD_OP_LOAD;
    vkCmdBeginQuery(cb, qp, 1, VK_QUERY_CONTROL_PRECISE_BIT);
    vkCmdBeginRendering(cb, &ri);
    vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, probe);
    vkCmdBindVertexBuffers(cb, 0, 1, &verts, &zero);
    vkCmdSetViewport(cb, 0, 1, &vp);
    vkCmdSetScissor(cb, 0, 1, &all);
    vkCmdDraw(cb, 3, 1, 0, 0);
    vkCmdEndRendering(cb);
    vkCmdEndQuery(cb, qp, 1);
    // As mk8_cr_try: one query result per predicate word, then a transfer -> conditional-rendering barrier.
    vkCmdCopyQueryPoolResults(cb, qp, 0, 1, pred, 0, 4, VK_QUERY_RESULT_WAIT_BIT);
    vkCmdCopyQueryPoolResults(cb, qp, 1, 1, pred, 4, 4, VK_QUERY_RESULT_WAIT_BIT);
    VkMemoryBarrier2 mb = {.sType = VK_STRUCTURE_TYPE_MEMORY_BARRIER_2, .srcStageMask = VK_PIPELINE_STAGE_2_TRANSFER_BIT,
                           .srcAccessMask = VK_ACCESS_2_TRANSFER_WRITE_BIT, .dstStageMask = VK_PIPELINE_STAGE_2_CONDITIONAL_RENDERING_BIT_EXT,
                           .dstAccessMask = VK_ACCESS_2_CONDITIONAL_RENDERING_READ_BIT_EXT};
    VkDependencyInfo md = {.sType = VK_STRUCTURE_TYPE_DEPENDENCY_INFO, .memoryBarrierCount = 1, .pMemoryBarriers = &mb};
    vkCmdPipelineBarrier2(cb, &md);
    CHECK(vkEndCommandBuffer(cb));
    VkSubmitInfo si = {.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &cb};
    CHECK(vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE));

    // A later submission, as mk8_cr_slot_begin: carry the occluded word into another buffer, then draw the four pixels.
    cb = cbs[1];
    CHECK(vkBeginCommandBuffer(cb, &bi));
    VkMemoryBarrier2 tb = mb;
    tb.dstStageMask = VK_PIPELINE_STAGE_2_TRANSFER_BIT;
    tb.dstAccessMask = VK_ACCESS_2_TRANSFER_READ_BIT;
    VkDependencyInfo td = {.sType = VK_STRUCTURE_TYPE_DEPENDENCY_INFO, .memoryBarrierCount = 1, .pMemoryBarriers = &tb};
    vkCmdPipelineBarrier2(cb, &td);
    VkBufferCopy carry = {.srcOffset = 4, .dstOffset = 0, .size = 4};
    vkCmdCopyBuffer(cb, pred, pred2, 1, &carry);
    vkCmdPipelineBarrier2(cb, &md);
    vkCmdBeginRendering(cb, &ri);
    vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, paint);
    vkCmdBindVertexBuffers(cb, 0, 1, &verts, &zero);
    vkCmdSetViewport(cb, 0, 1, &vp);
    // pixel 0: visible, mode 1 (draw)   pixel 1: visible, mode 0 (skip)
    // pixel 2: occluded, mode 1 (skip)  pixel 3: occluded, mode 0 (draw; predicate carried into the second buffer)
    struct { VkBuffer b; uint32_t off; int mode; } c[4] = {{pred, 0, 1}, {pred, 0, 0}, {pred, 4, 1}, {pred2, 0, 0}};
    for (int i = 0; i < 4; i++) {
        VkRect2D px = {{i, 0}, {1, 1}};
        vkCmdSetScissor(cb, 0, 1, &px);
        VkConditionalRenderingBeginInfoEXT cr = {.sType = VK_STRUCTURE_TYPE_CONDITIONAL_RENDERING_BEGIN_INFO_EXT, .buffer = c[i].b,
                                                 .offset = c[i].off, .flags = c[i].mode == 0 ? VK_CONDITIONAL_RENDERING_INVERTED_BIT_EXT : 0};
        begin(cb, &cr);
        vkCmdDraw(cb, 3, 1, 0, 0);
        end(cb);
    }
    vkCmdEndRendering(cb);
    VkImageMemoryBarrier2 tb2 = {.sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER_2, .srcStageMask = VK_PIPELINE_STAGE_2_COLOR_ATTACHMENT_OUTPUT_BIT,
                                 .srcAccessMask = VK_ACCESS_2_COLOR_ATTACHMENT_WRITE_BIT, .dstStageMask = VK_PIPELINE_STAGE_2_TRANSFER_BIT,
                                 .dstAccessMask = VK_ACCESS_2_TRANSFER_READ_BIT, .oldLayout = VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
                                 .newLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, .image = color,
                                 .subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1}};
    VkDependencyInfo id = {.sType = VK_STRUCTURE_TYPE_DEPENDENCY_INFO, .imageMemoryBarrierCount = 1, .pImageMemoryBarriers = &tb2};
    vkCmdPipelineBarrier2(cb, &id);
    VkBufferImageCopy bic = {.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}, .imageExtent = {4, 1, 1}};
    vkCmdCopyImageToBuffer(cb, color, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, readback, 1, &bic);
    CHECK(vkEndCommandBuffer(cb));
    si.pCommandBuffers = &cb;
    CHECK(vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE));
    CHECK(vkQueueWaitIdle(queue));

    uint64_t counts[2];
    CHECK(vkGetQueryPoolResults(dev, qp, 0, 2, sizeof counts, counts, 8, VK_QUERY_RESULT_64_BIT));
    uint32_t *px;
    CHECK(vkMapMemory(dev, rmem, 0, 16, 0, (void **)&px));
    int expect[4] = {1, 0, 0, 1}, bad = 0;
    for (int i = 0; i < 4; i++) {
        int drawn = px[i] == 0xFFFFFFFFu;
        if (drawn != expect[i]) bad = 1;
    }
    printf("samples %llu %llu pixels %08x %08x %08x %08x\n", (unsigned long long)counts[0], (unsigned long long)counts[1],
           px[0], px[1], px[2], px[3]);
    if (!counts[0] || counts[1]) bad = 1;
    return bad;
}
