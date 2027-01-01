#!/usr/bin/env bash
# Installs Orchex, or updates it when it is there already:
#
#   curl -fsSL https://raw.githubusercontent.com/ar5entum/orchex/main/install.sh | bash
#   curl -fsSL https://raw.githubusercontent.com/ar5entum/orchex/main/install.sh | bash -s -- --dry-run
#
# It downloads the source of one commit from GitHub, builds it in a temporary folder and puts one file in
# ~/.local/bin. It never uses sudo, never touches ~/.orchex, and asks before it installs anything else.
# Everything is in functions and the last line starts it, so a download that breaks off runs nothing.

REPO="ar5entum/orchex"
MARK="# orchex"

usage() {
  cat <<'EOF'
Installs Orchex, or updates it when it is there already.

  --prefix DIR     install DIR/bin/orchex            (default: ~/.local)
  --version REF    a commit or tag                   (default: the newest on main)
  --branch NAME    the newest commit of a branch     (default: main)
  --yes            install what is missing without asking
  --add-path       add the folder to PATH in your shell's profile, once
  --force          build again even if this commit is installed
  --dry-run        say what would happen and change nothing
  --uninstall      remove Orchex; ~/.orchex stays
  --help           this text
EOF
}

say() { printf '%s\n' "$*"; }
step() { printf '  %s\n' "$*"; }
die() { printf 'orchex-install: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }
# A path as a person writes it.
short() { case "$1" in "$HOME"/*) printf '~%s' "${1#"$HOME"}" ;; *) printf '%s' "$1" ;; esac; }

# The script itself comes in on standard input, so answers are read from the terminal.
ask() {
  [ "$YES" = 1 ] && return 0
  if ! ( : </dev/tty ) 2>/dev/null; then die "$1 needs a yes and there is no terminal to ask on; run it again with --yes"; fi
  local answer=""
  printf '  %s [y/N] ' "$1" >/dev/tty
  IFS= read -r answer </dev/tty || answer=""
  case "$answer" in y|Y|yes|Yes|YES) return 0 ;; *) return 1 ;; esac
}

sha256() { if have sha256sum; then sha256sum "$1" | cut -d' ' -f1; elif have shasum; then shasum -a 256 "$1" | cut -d' ' -f1; else echo unknown; fi; }

# get URL FILE: downloads over https and prints the HTTP status, or 000 when there was no answer.
get() {
  local code
  code=$(curl -sSL --proto '=https' --proto-redir '=https' --connect-timeout 20 --max-time 300 --retry 2 -o "$2" -w '%{http_code}' "$1" 2>/dev/null) || code=000
  printf '%s' "$code"
}

platform() {
  local os arch
  os=$(uname -s); arch=$(uname -m)
  case "$os" in
    Darwin)
      if [ "$arch" = x86_64 ] && [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = 1 ]; then
        die "this terminal runs under Rosetta; run the same command in a native one, or with 'arch -arm64 bash' in place of 'bash'"
      fi
      [ "$arch" = arm64 ] || die "Intel Macs are not supported: Blood, the language Orchex is built with, has no version for them"
      local major; major=$(sw_vers -productVersion 2>/dev/null | cut -d. -f1)
      [ "${major:-15}" -ge 15 ] 2>/dev/null || die "macOS 15 or newer is needed; this is $(sw_vers -productVersion)"
      PLATFORM="macOS arm64" ;;
    Linux)
      case "$arch" in
        x86_64|amd64) PLATFORM="Linux x86_64" ;;
        aarch64|arm64) PLATFORM="Linux arm64" ;;
        *) die "Linux on $arch is not supported; it has to be x86_64 or arm64" ;;
      esac ;;
    *) die "$os is not supported; Orchex runs on macOS (Apple silicon) and Linux (x86_64, arm64)" ;;
  esac
}

# The C compiler Blood needs. It comes from the system, where installing takes sudo or a dialog, so that is left to the person.
compiler() {
  if [ "${PLATFORM%% *}" = macOS ]; then
    xcode-select -p >/dev/null 2>&1 || die "the Xcode Command Line Tools are missing; run 'xcode-select --install', then this again"
    return
  fi
  local major=""
  have clang && major=$(clang --version 2>/dev/null | sed -n 's/.*version \([0-9][0-9]*\).*/\1/p' | head -1)
  [ "${major:-0}" -ge 16 ] && return
  local how="install clang 16 or newer with your package manager"
  if have apt-get; then how="run 'sudo apt-get install clang'"; elif have dnf; then how="run 'sudo dnf install clang'"; elif have pacman; then how="run 'sudo pacman -S clang'"; fi
  die "clang 16 or newer is needed${major:+, this is $major}; $how, then this again"
}

# Sets COMMIT, and TREE where GitHub's API says what it is.
resolve() {
  TREE="" COMMIT=""
  local code
  if printf '%s' "$REF" | grep -qE '^[0-9a-f]{40}$'; then COMMIT=$REF
  else
    # Where git itself asks: the API's answer can be a minute old, and would call an old commit the newest.
    code=$(get "https://github.com/$REPO.git/info/refs?service=git-upload-pack" "$WORK/refs")
    case "$code" in
      200) ;;
      000) die "could not reach github.com; check the connection and try again" ;;
      *) die "GitHub answered $code when asked for $REF; try again later" ;;
    esac
    # A tag can be a thing of its own; the line with ^{} then has its commit.
    COMMIT=$(tr '\000' '\n' <"$WORK/refs" | LC_ALL=C awk -v kind="$([ -n "$VERSION" ] && echo tags || echo heads)" -v ref="$REF" '
      { sha = substr($1, length($1) - 39) }
      $2 == "refs/" kind "/" ref { plain = sha }
      $2 == "refs/" kind "/" ref "^{}" { peeled = sha }
      END { print (peeled != "" ? peeled : plain) }')
    [ -n "$COMMIT" ] || [ -n "$VERSION" ] || die "there is no branch called $REF in github.com/$REPO"
  fi
  code=$(get "https://api.github.com/repos/$REPO/commits/${COMMIT:-$REF}" "$WORK/commit.json")
  if [ "$code" = 200 ]; then
    COMMIT=$(sed -n 's/^  "sha": "\([0-9a-f]\{40\}\)".*/\1/p' "$WORK/commit.json" | head -1)
    TREE=$(sed -n '/"tree": {/,/}/s/.*"sha": "\([0-9a-f]\{40\}\)".*/\1/p' "$WORK/commit.json" | head -1)
    [ -n "$COMMIT" ] || die "GitHub's answer about $REF could not be read; try again later"
    return
  fi
  case "$code" in
    404|422) die "there is no commit or tag called $REF in github.com/$REPO" ;;
    # With the whole commit known, the API is only needed for the closer check.
    *) [ -n "$COMMIT" ] || die "GitHub answered $code when asked for $REF; try again in an hour, or pass the full 40-character commit" ;;
  esac
}

# Downloads the commit into $WORK/src and makes sure it is that one, whole.
fetch() {
  local code said tree
  code=$(get "https://codeload.github.com/$REPO/tar.gz/$COMMIT" "$WORK/src.tar.gz")
  case "$code" in
    200) ;;
    404) die "github.com/$REPO has no commit $COMMIT" ;;
    000) die "the download broke off; check the connection and try again" ;;
    *) die "GitHub answered $code to the download; try again later" ;;
  esac
  gzip -t "$WORK/src.tar.gz" 2>/dev/null || die "the download is damaged; try again"
  # GitHub writes the commit at the start of the archive.
  said=$(gzip -dc "$WORK/src.tar.gz" 2>/dev/null | head -c 1024 | LC_ALL=C tr -c '0-9a-z=' '\n' | sed -n 's/^comment=\([0-9a-f]\{40\}\)$/\1/p' | head -1) || true
  [ "$said" = "$COMMIT" ] || die "the download is not commit ${COMMIT:0:7}; nothing was installed"
  mkdir "$WORK/src"
  tar -xzf "$WORK/src.tar.gz" -C "$WORK/src" --strip-components 1 || die "the download could not be unpacked; check the space in ${TMPDIR:-/tmp}"
  CHECKED="it names the commit"
  # With git at hand every file can be compared with what the commit says it holds.
  if [ -n "$TREE" ] && git --version >/dev/null 2>&1; then
    tree=$(cd "$WORK/src" && export GIT_DIR="$WORK/git" GIT_WORK_TREE="$WORK/src" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
      && git init -q && git add -A -f . 2>/dev/null && git write-tree) || tree=""
    [ "$tree" = "$TREE" ] || die "the files are not the ones of commit ${COMMIT:0:7}; nothing was installed"
    CHECKED="every file matches the commit"
  fi
}

# Sets BLOOD when the version in $1 is there.
find_blood() {
  BLOOD=""
  local at
  for at in "$HOME/.blood/toolchains/v$1/blood" "$(command -v blood 2>/dev/null || true)"; do
    # Blood keeps a cache in the home folder even for this, which a dry run must not leave.
    if [ -n "$at" ] && [ -x "$at" ] && [ "$(HOME="$WORK" XDG_CACHE_HOME="$WORK/cache" "$at" --version 2>/dev/null | head -1 | cut -d' ' -f2)" = "$1" ]; then BLOOD=$at; return 0; fi
  done
  return 1
}

install_blood() {
  local code keep=""
  # A Blood that is there already stays the one `blood` means.
  [ -e "$HOME/.blood/default" ] && keep="--no-default"
  code=$(get "https://blood-lang.org/install.sh" "$WORK/blood.sh")
  [ "$code" = 200 ] || die "could not get Blood's installer from blood-lang.org (HTTP $code); try again later"
  # shellcheck disable=SC2086
  sh "$WORK/blood.sh" --version "$1" $keep </dev/null >"$LOG" 2>&1 || die "installing Blood $1 failed: $(grep . "$LOG" | tail -1)"
  find_blood "$1" || die "Blood $1 was installed but does not run; see https://blood-lang.org"
}

AGENTS="claude codex gemini agy opencode"
find_agents() {
  FOUND=""
  local a
  for a in $AGENTS; do if have "$a" || [ -x "$HOME/.local/bin/$a" ]; then FOUND="$FOUND $a"; fi; done
  FOUND=${FOUND# }
}

# The official installer of a harness, which may ask questions of its own.
install_harness() {
  local name=$1 url=$2 with=$3 code
  code=$(get "$url" "$WORK/$name.sh")
  [ "$code" = 200 ] || { step "could not get $name's installer from $url (HTTP $code); Orchex is installed without it"; return 0; }
  if ( : </dev/tty ) 2>/dev/null; then "$with" "$WORK/$name.sh" </dev/tty; else "$with" "$WORK/$name.sh" </dev/null; fi || step "$name's installer did not finish; run it yourself later: curl -fsSL $url | $with"
}

path_line() {
  case "${SHELL##*/}" in
    fish) PROFILE="$HOME/.config/fish/config.fish"; LINE="fish_add_path \"$BIN\" $MARK" ;;
    bash) PROFILE="$HOME/.bashrc"; [ "$(uname -s)" = Darwin ] && PROFILE="$HOME/.bash_profile"; LINE="export PATH=\"$BIN:\$PATH\" $MARK" ;;
    zsh) PROFILE="${ZDOTDIR:-$HOME}/.zshrc"; LINE="export PATH=\"$BIN:\$PATH\" $MARK" ;;
    *) PROFILE="$HOME/.profile"; LINE="export PATH=\"$BIN:\$PATH\" $MARK" ;;
  esac
}

on_path() { case ":$PATH:" in *":$BIN:"*) return 0 ;; *) return 1 ;; esac; }
# Whether the background process of this very installation is running.
running() { have pgrep && pgrep -f "^$BIN/orchex daemon" >/dev/null 2>&1; }

uninstall() {
  [ -e "$BIN/orchex" ] || [ -e "$SHARE" ] || die "there is no Orchex in $(short "$BIN"); pass the --prefix it was installed with"
  [ -e "$SHARE/installed" ] || die "$(short "$BIN/orchex") was not put there by this installer, so it stays; remove it yourself if you mean to"
  running && die "Orchex is running; run '$(short "$BIN/orchex") stop', which ends its sessions, then this again"
  local f left line="" others
  path_line
  if [ "$DRY" = 1 ]; then say "Would remove $(short "$BIN/orchex") and $(short "$SHARE")"; else rm -f "$BIN/orchex" "$SHARE/installed"; rmdir "$SHARE" 2>/dev/null || true; say "Removed $(short "$BIN/orchex")"; fi
  others=$(find "$BIN" -mindepth 1 -maxdepth 1 ! -name orchex 2>/dev/null | head -1)
  for f in "${ZDOTDIR:-$HOME}/.zshrc" "$HOME/.bashrc" "$HOME/.bash_profile" "$HOME/.profile" "$HOME/.config/fish/config.fish"; do
    [ -f "$f" ] || continue
    line=""
    for left in "export PATH=\"$BIN:\$PATH\" $MARK" "fish_add_path \"$BIN\" $MARK"; do grep -qxF -- "$left" "$f" && line=$left; done
    [ -n "$line" ] || continue
    if [ -n "$others" ]; then step "the PATH line in $(short "$f") stays: other programs are in $(short "$BIN")"
    elif [ "$DRY" = 1 ]; then step "would take the PATH line out of $(short "$f")"
    else
      # Written into the same file, which may be a link and has its own permissions.
      { grep -vxF -- "$line" "$f" || true; } >"$WORK/profile"
      cat "$WORK/profile" >"$f"
      step "took the PATH line out of $(short "$f")"
    fi
  done
  say "Your settings, notes, worktrees and logs in ~/.orchex are still there. Blood and the agents stay too."
}

main() {
  set -euo pipefail
  YES=0 DRY=0 FORCE=0 ADD_PATH=0 REMOVE=0 PREFIX="" VERSION="" BRANCH=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --prefix|--version|--branch)
        [ $# -ge 2 ] && [ -n "$2" ] || die "$1 needs a value; --help shows how"
        case "$1" in --prefix) PREFIX=$2 ;; --version) VERSION=$2 ;; --branch) BRANCH=$2 ;; esac
        shift 2 ;;
      --yes|-y) YES=1; shift ;;
      --dry-run) DRY=1; shift ;;
      --force) FORCE=1; shift ;;
      --add-path) ADD_PATH=1; shift ;;
      --uninstall) REMOVE=1; shift ;;
      --help|-h) usage; exit 0 ;;
      *) die "there is no option $1; --help lists them" ;;
    esac
  done
  [ -n "${HOME:-}" ] || die "HOME is not set"
  [ -z "${SUDO_USER:-}" ] || die "run it without sudo; it only writes in your own home folder"
  [ -z "$VERSION" ] || [ -z "$BRANCH" ] || die "pass --version or --branch, not both"
  PREFIX=${PREFIX:-$HOME/.local}
  case "$PREFIX" in /*) ;; *) PREFIX="$PWD/$PREFIX" ;; esac
  PREFIX=${PREFIX%/}
  BIN="$PREFIX/bin" SHARE="$PREFIX/share/orchex"
  REF=${VERSION:-${BRANCH:-main}}
  case "$REF" in -*|*..*|*[!A-Za-z0-9._/-]*) die "$REF can't be a commit, tag or branch" ;; esac

  WORK=$(mktemp -d "${TMPDIR:-/tmp}/orchex-install.XXXXXX") || die "could not make a temporary folder in ${TMPDIR:-/tmp}"
  trap 'rm -rf "$WORK"' EXIT
  trap 'exit 130' INT TERM
  LOG="$WORK/log"
  if [ "$REMOVE" = 1 ]; then uninstall; exit 0; fi

  local tool
  for tool in curl tar gzip sed; do have "$tool" || die "$tool is missing; install it and run this again"; done
  platform
  compiler
  resolve

  local was="" verb="Installing" need now code
  [ -f "$SHARE/installed" ] && was=$(sed -n 's/^commit=//p' "$SHARE/installed")
  if [ -e "$BIN/orchex" ] && [ -z "$was" ]; then
    [ "$DRY" = 1 ] || ask "$(short "$BIN/orchex") is there but not from this installer. Replace it?" || die "left $(short "$BIN/orchex") as it is; pass another --prefix"
  fi
  [ -n "$was" ] && verb="Updating"
  if [ "$was" = "$COMMIT" ] && [ "$FORCE" = 0 ] && [ -x "$BIN/orchex" ] && [ "$(sha256 "$BIN/orchex")" = "$(sed -n 's/^sha256=//p' "$SHARE/installed")" ]; then
    say "Orchex is up to date: commit ${COMMIT:0:7} in $(short "$BIN/orchex")"
    [ "$DRY" = 1 ] || finish_path
    exit 0
  fi

  # Which Blood it takes is in the source, at that commit.
  code=$(get "https://raw.githubusercontent.com/$REPO/$COMMIT/package.blood" "$WORK/package.blood")
  case "$code" in 200) ;; 404) die "github.com/$REPO has no commit $COMMIT" ;; *) die "could not read package.blood from GitHub (HTTP $code); try again later" ;; esac
  need=$(sed -n 's/.*toolchain: "\([0-9.]*\)".*/\1/p' "$WORK/package.blood" | head -1)
  now=$(sed -n 's/.*version: "\([0-9.]*\)".*/\1/p' "$WORK/package.blood" | head -1)
  [ -n "$need" ] || die "commit ${COMMIT:0:7} does not say which Blood it needs; pick another with --version"

  say "$verb Orchex $now, commit ${COMMIT:0:7}${was:+ (${was:0:7} is installed)}, for $PLATFORM"
  local want_blood=0 want_pi=0 want_claude=0
  find_blood "$need" || want_blood=1
  have pi || want_pi=1
  find_agents
  [ -n "$FOUND" ] || want_claude=1
  step "to        $(short "$BIN/orchex")"
  if [ "$want_blood" = 1 ]; then step "missing   Blood $need, the compiler: about 50 MB into ~/.blood, from blood-lang.org"; else step "found     Blood $need"; fi
  if [ "$want_pi" = 1 ]; then step "missing   Pi, which the main chat runs on: its own installer, from pi.dev"; else step "found     Pi"; fi
  if [ "$want_claude" = 1 ]; then step "missing   an agent ($AGENTS): Claude Code into ~/.local, from claude.ai"; else step "found     agents: $FOUND"; fi
  git --version >/dev/null 2>&1 || step "missing   git, which sessions need for worktrees; install it with your package manager"
  if [ "$DRY" = 1 ]; then
    step "then      download, check, build, and put it in place"
    on_path || { path_line; step "PATH      $(short "$BIN") is not on it; $([ "$ADD_PATH" = 1 ] && echo "would add to" || echo "you would add to") $(short "$PROFILE"): $LINE"; }
    say "Dry run: nothing was changed."
    exit 0
  fi

  # All questions first, so that what follows needs nobody.
  if [ "$want_blood" = 1 ]; then ask "Install Blood $need into ~/.blood?" || die "Orchex can't be built without Blood $need; nothing was changed"; fi
  if [ "$want_pi" = 1 ]; then ask "Install Pi with its own installer?" || want_pi=no; fi
  if [ "$want_claude" = 1 ]; then ask "Install Claude Code with its own installer?" || want_claude=no; fi
  mkdir -p "$BIN" "$SHARE" 2>/dev/null && [ -w "$BIN" ] && [ -w "$SHARE" ] || die "can't write to $(short "$PREFIX"); pick a folder of yours with --prefix"

  if [ "$want_blood" = 1 ]; then step "installing Blood $need"; install_blood "$need"; fi
  step "downloading ${COMMIT:0:7}"
  fetch
  step "checked: $CHECKED"
  step "building, which takes a few seconds"
  if ! ( cd "$WORK/src" && "$BLOOD" pkg fetch && "$BLOOD" build -o orchex ) </dev/null >"$LOG" 2>&1 || [ ! -x "$WORK/src/orchex" ]; then
    local kept; kept=$(mktemp "${TMPDIR:-/tmp}/orchex-build.XXXXXX"); cat "$LOG" >"$kept"
    die "the build failed and nothing was replaced; what it said is in $kept"
  fi
  "$WORK/src/orchex" --help >/dev/null 2>&1 || die "the new build does not run on this computer; nothing was replaced"
  # In one step, so there is never half a program, and one that is running is not disturbed.
  cp "$WORK/src/orchex" "$BIN/.orchex.new.$$" && mv -f "$BIN/.orchex.new.$$" "$BIN/orchex" || { rm -f "$BIN/.orchex.new.$$"; die "could not write $(short "$BIN/orchex")"; }
  printf 'version=%s\ncommit=%s\nref=%s\nsha256=%s\n' "$now" "$COMMIT" "$REF" "$(sha256 "$BIN/orchex")" >"$SHARE/installed"

  [ "$want_pi" != 1 ] || install_harness pi https://pi.dev/install.sh sh
  [ "$want_claude" != 1 ] || install_harness claude https://claude.ai/install.sh bash

  say ""
  say "Orchex $now is $([ -n "$was" ] && echo updated || echo installed)."
  step "commit    $COMMIT"
  step "program   $(short "$BIN/orchex")"
  [ "$want_pi" != no ] || step "without   Pi, so the main chat won't start: curl -fsSL https://pi.dev/install.sh | sh"
  [ "$want_claude" != no ] || step "without   an agent, so sessions won't start: curl -fsSL https://claude.ai/install.sh | bash"
  if running; then step "running   leave with ctrl+b d and open it again; 'orchex stop' first renews the background process too, and ends its sessions"; fi
  finish_path
  say "Next:"
  step "orchex doctor    checks the agent programs"
  step "orchex           opens it"
}

# What there is to do for the shell to find it.
finish_path() {
  path_line
  if ! on_path; then
    if grep -qxF -- "$LINE" "$PROFILE" 2>/dev/null; then step "PATH      $(short "$PROFILE") has it already; open a new terminal"
    elif [ "$ADD_PATH" = 1 ]; then
      mkdir -p "$(dirname "$PROFILE")"
      # A last line without an end would run into this one.
      if [ -s "$PROFILE" ] && [ -n "$(tail -c 1 "$PROFILE")" ]; then echo >>"$PROFILE"; fi
      printf '%s\n' "$LINE" >>"$PROFILE"
      step "PATH      added to $(short "$PROFILE"); open a new terminal"
    else
      step "PATH      $(short "$BIN") is not on it. Add this line to $(short "$PROFILE"), or run this again with --add-path:"
      say "$LINE"
    fi
  else
    local first; first=$(command -v orchex || true)
    if [ -n "$first" ] && [ "$first" != "$BIN/orchex" ]; then step "note      'orchex' starts another one, $(short "$first"), which comes first on your PATH"; fi
  fi
}

main "$@"
