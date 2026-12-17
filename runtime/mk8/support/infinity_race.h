// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 anarqz (InfinityMP) and contributors. Part of MK8-online, GPL-3.0-or-later (see LICENSE).
// The course the player races on, for an Infinity server's list of rooms. Included by settings_page.c: `racing` is what
// race_scene_players found on this UI tick, which also checked every pointer on the way to the race's rules.
//   RECOMP_INFINITY_RACE  the game writes, the launcher (apps/launcher/src/infinity/rooms.rs) reads: a course id, or 0
static uint32_t infinity_race_course(void) {
    uint64_t app=LD64(MAIN_BASE+0x1358c70);
    uint64_t rules=LD64(LD64(LD64(app+0x28)+0x240)+0x10);
    return race_heap(rules,0x1a4,HEAP_BASE+kernel_heap_size()) ? LD32(rules+0x1a0) : 0;
}

static void infinity_race_report(bool racing) {
    static uint64_t next;
    static uint32_t last;
    const char *path=getenv("RECOMP_INFINITY_RACE");
    uint64_t now=plat_now_ns();
    if(!path || !*path || now<next) return;
    next=now+1000000000ull;
    uint32_t course=racing ? infinity_race_course() : 0;
    if(course==last) return;
    FILE *f=fopen(path,"w");
    if(!f) return;
    bool written=fprintf(f,"%u\n",course)>0;
    if(!fclose(f) && written) last=course;
}
