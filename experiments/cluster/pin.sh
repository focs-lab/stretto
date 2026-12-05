# Sourced by the submit-*.sh scripts: the code a series' jobs run, a worktree of the checkout pinned
# at its HEAD, build/cluster/src/<commit>, as submit-protocol.sh makes it. A git pull while the jobs
# are pending (collect.sh pulls and pushes in this checkout) then changes neither their code nor
# the commit their rows name; each job's setup step checks that its code is that commit
# (STRETTO_PINNED) and records it in job.json. The worktree shares the checkout's builds
# (third_party/apps, study/apps) and job outputs (build/cluster) through symbolic links.
#   pin_worktree   sets W (the worktree, or R itself with PIN=0) and exports STRETTO_PINNED; with
#                  DRY=1 makes nothing. PIN_COMMIT pins another commit than HEAD: the series
#                  submitted in turns (S1 to S4 of 5 Dec 2026) name one commit although collect.sh
#                  adds result commits between the turns
pin_worktree() {
    local sha
    sha=$(git -C "$R" rev-parse "${PIN_COMMIT:-HEAD}^{commit}"); W="$R"
    [ "${PIN:-1}" = 1 ] || return 0
    W="$R/build/cluster/src/${sha:0:12}"
    export STRETTO_PINNED="$sha"
    [ "${DRY:-0}" = 1 ] && return 0
    [ -e "$W/.git" ] || git -C "$R" worktree add -q --detach "$W" "$sha"
    [ "$(git -C "$W" rev-parse HEAD)" = "$sha" ] && [ -z "$(git -C "$W" status --porcelain --untracked-files=no)" ] \
        || { echo "pin.sh: the worktree $W is not a clean checkout of $sha" >&2; return 1; }
    mkdir -p "$R/third_party/apps" "$R/study/apps" "$R/build/cluster" "$W/build" "$W/study"
    [ -L "$W/third_party/apps" ] || ln -s "$R/third_party/apps" "$W/third_party/apps"
    [ -e "$W/study/apps" ] || ln -s "$R/study/apps" "$W/study/apps"
    [ -L "$W/build/cluster" ] || ln -s "$R/build/cluster" "$W/build/cluster"
}
