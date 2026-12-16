enum {
    MK8_DP_EXEC, MK8_DP_DRAW, MK8_DP_RESOURCE, MK8_DP_COPY, MK8_DP_DESCRIPTORS,
    MK8_DP_ALLOCATE, MK8_DP_UPDATE, MK8_DP_DYNAMIC, MK8_DP_RECORD, MK8_DP_WAIT,
    MK8_DP_PIPELINE, MK8_DP_CATEGORIES
};
enum {
    MK8_DP_QUERY = 1, MK8_DP_STORE = 2, MK8_DP_SPECIAL = 4,
    MK8_DP_FEEDBACK = 8, MK8_DP_UPLOAD = 16, MK8_DP_MUTATION = 32
};
typedef struct Mk8DpScope {
    struct Mk8DpScope *parent;
    uint64_t start, uploads, feedback;
    unsigned category;
    bool active;
} Mk8DpScope;
static bool mk8_dp_enabled;
static _Thread_local Mk8DpScope *mk8_dp_top;
static _Thread_local struct {
    uint64_t ns[MK8_DP_CATEGORIES], calls[MK8_DP_CATEGORIES];
    uint64_t passes, candidate_passes, draws, candidate_draws, longest, rejected[6];
    uint64_t pass_draws, frames;
    unsigned reasons, pending_reasons;
    bool in_pass;
} mk8_dp;

static void mk8_dp_reject(unsigned reasons);

static void mk8_dp_enter(Mk8DpScope *scope, unsigned category) {
    if (!mk8_dp_enabled || (!mk8_dp_top && category != MK8_DP_EXEC)) return;
    uint64_t now = SDL_GetTicksNS();
    scope->parent = mk8_dp_top;
    if (scope->parent) mk8_dp.ns[scope->parent->category] += now - scope->parent->start;
    scope->category = category;
    scope->start = now;
    scope->uploads = stat_upload_bytes;
    scope->feedback = stat_feedback_copies;
    scope->active = true;
    mk8_dp.calls[category]++;
    mk8_dp_top = scope;
}

static void mk8_dp_leave(Mk8DpScope *scope) {
    if (!scope->active) return;
    uint64_t now = SDL_GetTicksNS();
    mk8_dp.ns[scope->category] += now - scope->start;
    mk8_dp_top = scope->parent;
    if (scope->parent) scope->parent->start = now;
    if (scope->uploads != stat_upload_bytes) mk8_dp_reject(MK8_DP_UPLOAD);
    if (scope->feedback != stat_feedback_copies) mk8_dp_reject(MK8_DP_FEEDBACK);
}

static void mk8_dp_phase(Mk8DpScope *scope, unsigned category) {
    if (!scope->active) return;
    uint64_t now = SDL_GetTicksNS();
    mk8_dp.ns[scope->category] += now - scope->start;
    scope->category = category;
    scope->start = now;
}

#define MK8_DP_SCOPE(category) \
    Mk8DpScope mk8_dp_scope __attribute__((cleanup(mk8_dp_leave))) = {0}; \
    mk8_dp_enter(&mk8_dp_scope, category)
#define MK8_DP_CALL(category, call) ({ MK8_DP_SCOPE(category); call; })

static void mk8_dp_pass_begin(void) {
    if (!mk8_dp_enabled) return;
    mk8_dp.in_pass = true;
    mk8_dp.pass_draws = 0;
    mk8_dp.reasons = mk8_dp.pending_reasons;
    mk8_dp.pending_reasons = 0;
}

static void mk8_dp_reject(unsigned reasons) {
    if (!mk8_dp_enabled) return;
    if (mk8_dp.in_pass) mk8_dp.reasons |= reasons;
    else mk8_dp.pending_reasons |= reasons;
}

static void mk8_dp_draw(unsigned reasons) {
    if (!mk8_dp_enabled || !mk8_dp.in_pass) return;
    mk8_dp.pass_draws++;
    mk8_dp.reasons |= reasons;
}

static void mk8_dp_pass_end(void) {
    if (!mk8_dp_enabled || !mk8_dp.in_pass) return;
    mk8_dp.passes++;
    mk8_dp.draws += mk8_dp.pass_draws;
    if (!mk8_dp.reasons && mk8_dp.pass_draws) {
        mk8_dp.candidate_passes++;
        mk8_dp.candidate_draws += mk8_dp.pass_draws;
        if (mk8_dp.pass_draws > mk8_dp.longest) mk8_dp.longest = mk8_dp.pass_draws;
    }
    for (unsigned i = 0; i < 6; i++)
        if (mk8_dp.reasons & (1u << i)) mk8_dp.rejected[i] += mk8_dp.pass_draws;
    mk8_dp.in_pass = false;
}

static void mk8_dp_frame(uint64_t frame) {
    if (!mk8_dp_enabled || ++mk8_dp.frames % 120) return;
    LOG("[mk8:draw-profile] frame=%llu cumulative=1 exclusive_ns exec=%llu draw=%llu resource=%llu copy=%llu descriptors=%llu allocate=%llu update=%llu dynamic=%llu record=%llu wait=%llu pipeline=%llu\n",
        (unsigned long long)frame,
        (unsigned long long)mk8_dp.ns[MK8_DP_EXEC], (unsigned long long)mk8_dp.ns[MK8_DP_DRAW],
        (unsigned long long)mk8_dp.ns[MK8_DP_RESOURCE], (unsigned long long)mk8_dp.ns[MK8_DP_COPY],
        (unsigned long long)mk8_dp.ns[MK8_DP_DESCRIPTORS], (unsigned long long)mk8_dp.ns[MK8_DP_ALLOCATE],
        (unsigned long long)mk8_dp.ns[MK8_DP_UPDATE], (unsigned long long)mk8_dp.ns[MK8_DP_DYNAMIC],
        (unsigned long long)mk8_dp.ns[MK8_DP_RECORD], (unsigned long long)mk8_dp.ns[MK8_DP_WAIT],
        (unsigned long long)mk8_dp.ns[MK8_DP_PIPELINE]);
    LOG("[mk8:draw-profile] passes=%llu candidate_passes=%llu draws=%llu candidate_draws=%llu longest=%llu reject_query=%llu reject_store=%llu reject_special=%llu reject_feedback=%llu reject_upload=%llu reject_mutation=%llu candidates_are_not_parallel_safety_proof=1\n",
        (unsigned long long)mk8_dp.passes, (unsigned long long)mk8_dp.candidate_passes,
        (unsigned long long)mk8_dp.draws, (unsigned long long)mk8_dp.candidate_draws, (unsigned long long)mk8_dp.longest,
        (unsigned long long)mk8_dp.rejected[0], (unsigned long long)mk8_dp.rejected[1],
        (unsigned long long)mk8_dp.rejected[2], (unsigned long long)mk8_dp.rejected[3],
        (unsigned long long)mk8_dp.rejected[4], (unsigned long long)mk8_dp.rejected[5]);
}
