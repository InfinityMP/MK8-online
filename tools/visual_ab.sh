#!/bin/bash
# Visual A/B of two runtime builds on the Steam Machine test kit (SD card mk8-online/tests: run_race.sh, p1_moon.txt).
#   visual_ab.sh NAME BUILD_A BUILD_B ["ENV=1 ..." for B]     A, B, then A again (the noise floor), compared
#   STABLE=1 visual_ab.sh NAME BUILD_A                         A twice: which captured frames repeat between runs
# Berlin 8P split60 by default. Captures every SHOT_STEP frames from SHOT_FIRST to SHOT_LAST (the game exits after
# the last). Races diverge between runs mid-race (item luck, CPU racers): capture densely where they repeat (course
# intro, countdown: find it with STABLE=1) and let MATCH frames of offset be absorbed (load times shift the count).
# Other modes: MODE=time-trial CUP=moon TRACK=0 P1F=none (run_race.sh's own input, one player).
# BUILD_* name folders under data/builds/ (…/host-optimized). Start it with systemd-run --user, only when the
# machine is free. Needs compare_shots.py next to this script.
set -u
K=${MK8_KIT:?set MK8_KIT to the test kit folder (data/builds, tests)}
T=$K/tests; D=$K/data/builds
name=$1; a=$2; b=${3:-}; envb=${4:-}
export MK8_GAMEID=11308311954512150528 NO_VK_PROF=1
MODE=${MODE:-mp8}
P1F=${P1F:-$T/p1_moon.txt}
first=${SHOT_FIRST:-3000}; last=${SHOT_LAST:-4400}; step=${SHOT_STEP:-20}
match=${MATCH:-60}
case $MODE in mp5|mp6|mp7|mp8) grid=${GRID:-4x2}; eight="MK8_EIGHT_PLAYERS=1";; mp3|mp4) grid=${GRID:-2x2}; eight="";;
              mp2) grid=${GRID:-1x2}; eight="";; *) grid=${GRID:-}; eight="";; esac
where=(); [ -n "${CUP:-}" ] && where=("$CUP" "${TRACK:-0}")
run() {  # label build extra-env
  local N=$D/$2/host-optimized p1=()
  [ "$P1F" != none ] && p1=("$(cat "$P1F")")
  $T/run_race.sh "$1" $MODE $last "${where[@]}" -- LARECOMP_WINDOW_SHOT=$first:$last:$step B=$N LARECOMP_GAME_LIB=$N/mk8dgame.so \
    $eight "${p1[@]}" "INI:fullscreen = 1" "INI:resolution = 1" "INI:split_screen_60fps = 1" $3
  sleep 20
}
grid_arg=(); [ -n "$grid" ] && grid_arg=(--grid "$grid")
if [ -n "${STABLE:-}" ]; then
  run $name-a1 $a ""
  run $name-a2 $a ""
  python3 -I $T/compare_shots.py --stable $T/$name-a1 $T/$name-a2 --match $match | tee $T/$name-stable.txt
else
  run $name-a1 $a ""
  run $name-b $b "$envb"
  run $name-a2 $a ""
  python3 -I $T/compare_shots.py $T/$name-a1 $T/$name-b --floor $T/$name-a2 --match $match "${grid_arg[@]}" \
    --out $T/$name-cmp | tee $T/$name-cmp.txt
fi
echo SERIES-DONE
