#!/usr/bin/env bash
# macOS/Linux dotfiles installer: symlinks configs into place, optionally installs tools.
# --system (needs sudo) installs to /etc/xdg for all users, plus the Linux NAS/borgmatic backup files.
# Short flags (mkdir -p, rm -f, ln -s) on purpose: macOS BSD tools don't accept the long forms.
set -o errexit -o nounset -o pipefail

DOTFILES="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly DOTFILES
readonly SHARED="$DOTFILES/config/shared"
readonly LINUX="$DOTFILES/config/linux"
readonly HARNESSES="$DOTFILES/harnesses"
# Generated from $HARNESSES/agents: Kilo and Claude Code disagree on the frontmatter shape of `tools`
readonly KILO_AGENTS="$HARNESSES/kilo/agents"

# ANSI colors for terminal output
readonly RED=$'\033[31m'
readonly GREEN=$'\033[32m'
readonly YELLOW=$'\033[33m'
readonly MAGENTA=$'\033[35m'
readonly CYAN=$'\033[36m'
readonly NORMAL=$'\033[0m'

# Options (set by parse_args; FORCE may also be set by the overwrite prompt)
FORCE=false
DRY_RUN=false
SKIP_TOOLS=false
UPDATE=false
SYSTEM=false
CONFIG_BASE="$HOME/.config"

usage() {
    cat << EOF
Usage: $(basename "$0") [options]

  -f, --force      replace existing files and links without asking
  -n, --dry-run    show what would change, change nothing
  -u, --update     settings only, no tool installation
      --skip-tools skip tool installation
  -s, --system     install for all users to /etc/xdg (run with sudo)
  -h, --help       show this help
EOF
}

command_exists() {
    command -v "$1" &>/dev/null;
}
is_macos() {
    [[ "$(uname)" == "Darwin" ]];
}

# Remove an existing path before replacing it. Returns 1 (caller skips) unless --force or the prompt allowed it.
clear_existing() {
    local path="$1"
    if ! $FORCE; then
        echo "   ${YELLOW}SKIP: $path exists (use -f to overwrite)${NORMAL}";
        return 1
    fi
    if $DRY_RUN; then
        echo "   Would remove: $path";
    else
        rm -rf "$path"
    fi
}

symlink() {
    local target="$1"
    local link="$2"

    if [[ -L "$link" && "$(readlink "$link")" == "$target" ]]; then
        echo "   ${YELLOW}SKIP: $link already linked correctly${NORMAL}";
        return 0
    fi
    # A link into this repo is ours: it follows files that move here, without --force
    if [[ -L "$link" && "$(readlink "$link")" == "$DOTFILES/"* ]]; then
        $DRY_RUN || rm -f "$link"
    elif [[ -L "$link" || -e "$link" ]]; then
        clear_existing "$link" || return 0
    fi

    if $DRY_RUN; then
        echo "   Would link: $link -> $target";
    else
        mkdir -p "$(dirname "$link")"
        ln -s "$target" "$link"
        echo "   ${GREEN}OK: $link -> $target${NORMAL}";
    fi
}

# Copy (not link) a file whose installed copy is meant to diverge locally, e.g. settings.json.
# A diverged copy is only replaced with --force (or a yes at the prompt), like symlink().
copy_file() {
    local source="$1"
    local dest="$2"

    # An old symlink from before this file was copied: always replace it
    if [[ -L "$dest" ]]; then
        if $DRY_RUN; then
            echo "   Would remove old link: $dest";
        else
            rm -f "$dest"
        fi
    fi

    if [[ -f "$dest" && ! -L "$dest" ]]; then
        if diff -q "$source" "$dest" &>/dev/null; then
            echo "   ${YELLOW}SKIP: $dest up to date${NORMAL}";
            return 0
        fi
        if ! $FORCE; then
            echo "   ${YELLOW}SKIP: $dest differs from the repo copy (use -f to overwrite; reconcile manually)${NORMAL}";
            return 0
        fi
    fi

    if $DRY_RUN; then
        echo "   Would copy: $source -> $dest";
    else
        mkdir -p "$(dirname "$dest")"
        cp "$source" "$dest"
        echo "   ${GREEN}OK: $dest (copied)${NORMAL}";
    fi
}

# Install a root-owned copy (never a symlink): root must not execute or read config from a user-writable
# repo, or any user-level compromise becomes root. Linux only (GNU install/stat).
install_root_file() {
    local source="$1"
    local dest="$2"
    local mode="$3"

    if [[ -f "$dest" ]] && diff --brief "$source" "$dest" &>/dev/null \
        && [[ "$(stat --format=%a "$dest")" == "$mode" ]]; then
        echo "   ${YELLOW}SKIP: $dest up to date${NORMAL}";
    elif $DRY_RUN; then
        echo "   Would install: $source -> $dest (root:root $mode)";
    else
        install -D --owner=root --group=root --mode="$mode" "$source" "$dest"
        echo "   ${GREEN}OK: $dest (root:root $mode)${NORMAL}";
    fi
}

# Remove top-level symlinks in each dir that point into $DOTFILES at a path that no longer exists.
# Never touches real files or links pointing outside the repo.
prune_stale_links() {
    local dir entry target
    for dir in "$@"; do
        [[ -d "$dir" ]] || continue
        for entry in "$dir"/*; do
            [[ -L "$entry" ]] || continue
            target="$(readlink "$entry")"
            [[ "$target" == "$DOTFILES/"* && ! -e "$target" ]] || continue
            if $DRY_RUN; then
                echo "   Would prune: $entry -> $target (source deleted)";
            else
                rm -f "$entry"
                echo "   ${GREEN}OK: pruned $entry (source deleted)${NORMAL}";
            fi
        done
    done
}

# Regenerate the Kilo-only agent tree from the shared one.
# Claude Code wants `tools: Read, Grep, Glob`; Kilo's schema wants a map of tool id -> enabled and
# rejects the string form, so the `tools` key alone is rewritten at install time.
sync_kilo_agents() {
    local source_file name

    if $DRY_RUN; then
        echo "   Would regenerate: $KILO_AGENTS from $HARNESSES/agents";
        return 0
    fi

    mkdir -p "$KILO_AGENTS"
    rm -f "$KILO_AGENTS"/*.md
    for source_file in "$HARNESSES/agents"/*.md; do
        [[ -f "$source_file" ]] || continue
        name="$(basename "$source_file")"
        # Only a line with a value after `tools:` is rewritten; an existing map is left alone.
        awk '
            /^tools:[ \t]/ {
                count = split(substr($0, index($0, ":") + 1), names, ",")
                print "tools:"
                for (tool_index = 1; tool_index <= count; tool_index++) {
                    tool = tolower(names[tool_index])
                    gsub(/[ \t]/, "", tool)
                    if (tool != "") print "  " tool ": true"
                }
                next
            }
            { print }
        ' "$source_file" > "$KILO_AGENTS/$name"
    done
    echo "   ${GREEN}OK: pruned $KILO_AGENTS (generated)${NORMAL}";
}

parse_args() {
    while (( $# > 0 )); do
        case "$1" in
            -f|--force) FORCE=true ;;
            -n|--dry-run) DRY_RUN=true ;;
            -s|--system) SYSTEM=true ;;
            --skip-tools) SKIP_TOOLS=true ;;
            -u|--update) UPDATE=true ;;
            -h|--help) usage; exit 0 ;;
            *) echo "   ${RED}ERROR: unknown option: $1${NORMAL}" >&2; usage >&2; exit 1 ;;
        esac
        shift
    done

    if $SYSTEM && (( EUID != 0 )); then
        echo "   ${RED}ERROR: --system requires root privileges. Run with sudo.${NORMAL}" >&2;
        exit 1
    fi
    if $SYSTEM; then
        CONFIG_BASE="/etc/xdg"
    fi
}

print_banner() {
    heading="Dotfiles Installer for macOS/Linux"
    echo ""
    echo "${MAGENTA}$heading${NORMAL}"
    echo "${MAGENTA}${heading//?/=}${NORMAL}"
    echo "Source: $DOTFILES"
    echo "Config: $DOTFILES/config"
    echo "Method: Symlinks"
    if $DRY_RUN; then
        echo "${YELLOW}(DRY RUN - no changes will be made)${NORMAL}";
    fi
    if $UPDATE; then
        echo "${YELLOW}(UPDATE MODE - settings only, no tool installation)${NORMAL}";
    fi
    if $SYSTEM; then
        echo "${YELLOW}(SYSTEM-WIDE - installing to /etc/xdg for all users)${NORMAL}";
    fi
    echo ""
}

# Ask once whether to replace existing files (skipped with -f or --dry-run; "no" when there's no terminal)
prompt_overwrite() {
    if $FORCE || $DRY_RUN; then
        return 0
    fi
    local response=""
    echo "${YELLOW}Existing config files will be skipped by default.${NORMAL}"
    read -r -p "Replace existing files with symlinks? [y/N] " response || response=""
    case "$response" in
        [yY][eE][sS]|[yY]) FORCE=true ;;
        *) ;;
    esac
    echo ""
}

# ---------- configs ----------

install_app_configs() {
    echo "${CYAN}:: Neovim${NORMAL}";
    symlink "$SHARED/nvim" "$CONFIG_BASE/nvim"

    echo "${CYAN}:: yazi${NORMAL}";
    symlink "$SHARED/yazi" "$CONFIG_BASE/yazi"

    echo "${CYAN}:: Eza${NORMAL}";
    symlink "$SHARED/eza" "$CONFIG_BASE/eza"

    echo "${CYAN}:: Starship Config${NORMAL}";
    symlink "$SHARED/starship/starship.toml" "$CONFIG_BASE/starship.toml"

    echo "${CYAN}:: Pixi Config${NORMAL}";
    symlink "$SHARED/pixi" "$CONFIG_BASE/pixi"

    echo "${CYAN}:: Ruff Config${NORMAL}";
    symlink "$SHARED/ruff" "$CONFIG_BASE/ruff"

    echo "${CYAN}:: Ghostty${NORMAL}";
    symlink "$SHARED/ghostty" "$CONFIG_BASE/ghostty"
}

# User only, not system-wide
install_user_configs() {
    echo "${CYAN}:: ~/.condarc${NORMAL}";
    # Copied: each machine adds its own channels and auth to ~/.condarc
    copy_file "$SHARED/conda/.condarc" "$HOME/.condarc"

    echo "${CYAN}:: ~/.config/git/config${NORMAL}";
    # Copied: without a ~/.gitconfig, `git config --global` writes here, and a link would put that in the repo.
    # ~/.gitconfig is left alone; git reads both, and it wins where they differ.
    copy_file "$SHARED/git/config" "$HOME/.config/git/config"

    # Keeps every repo's .harness/ out of git status
    echo "${CYAN}:: ~/.gitignore${NORMAL}";
    symlink "$SHARED/git/ignore" "$HOME/.config/git/ignore"

    echo "${CYAN}:: ~/.bash_profile${NORMAL}";
    symlink "$SHARED/bash/bash_profile" "$HOME/.bash_profile"

    echo "${CYAN}:: ~/.bashrc${NORMAL}";
    symlink "$SHARED/bash/bashrc" "$HOME/.bashrc"

    echo "${CYAN}:: ~/.bash_logout${NORMAL}";
    symlink "$SHARED/bash/bash_logout" "$HOME/.bash_logout"

    echo "${CYAN}:: ~/.bash_aliases${NORMAL}";
    symlink "$SHARED/bash/bash_aliases" "$HOME/.bash_aliases"
    # Older installs linked it as ~/.bash-aliases, which now points at nothing
    if [[ -L "$HOME/.bash-aliases" && "$(readlink "$HOME/.bash-aliases")" == "$DOTFILES/"* ]]; then
        if $DRY_RUN; then
            echo "   Would remove old link: $HOME/.bash-aliases";
        else
            rm -f "$HOME/.bash-aliases"
        fi
    fi

    echo "${CYAN}:: ~/.bashrc-functions${NORMAL}";
    symlink "$SHARED/bash/bashrc-functions" "$HOME/.bashrc-functions"

    echo "${CYAN}:: ~/.inputrc${NORMAL}";
    symlink "$SHARED/input/.inputrc" "$HOME/.inputrc"

    if ! is_macos; then
        echo "${CYAN}:: ~/.local/bin/display-off, display-wake, display-reapply${NORMAL}";
        symlink "$LINUX/local/bin/display-off" "$HOME/.local/bin/display-off"
        symlink "$LINUX/local/bin/display-wake" "$HOME/.local/bin/display-wake"
        symlink "$LINUX/local/bin/display-reapply" "$HOME/.local/bin/display-reapply"

        echo "${CYAN}:: Nautilus extensions${NORMAL}";
        symlink "$LINUX/local/share/nautilus-python" "$HOME/.local/share/nautilus-python"

        echo "${CYAN}:: GNOME extension (vim-app-switcher)${NORMAL}";
        local extension="gnome-shell/extensions/vim-app-switcher@my-dotfiles"
        symlink "$LINUX/local/share/$extension" "$HOME/.local/share/$extension"
    fi
}

# Kilo no longer falls back to opencode config: remove our old link so Kilo stops warning about ~/.config/opencode
remove_legacy_opencode_link() {
    local link="$HOME/.config/opencode/AGENTS.md"
    [[ -L "$link" && "$(readlink "$link")" == "$DOTFILES/"* ]] || return 0
    if $DRY_RUN; then
        echo "   Would remove: legacy ~/.config/opencode/AGENTS.md link";
    else
        rm -f "$link"
        rmdir "$HOME/.config/opencode" 2>/dev/null || true
        echo "   ${GREEN}OK: removed legacy opencode config link${NORMAL}";
    fi
}

# Claude Code + Kilo harness config (user only). OpenCode prefs live in harnesses/opencode/ but are intentionally
# NOT linked to ~/.config/opencode: Kilo warns on that dir.
install_harness_configs() {
    echo "${CYAN}:: Harnesses - canonical shared directory${NORMAL}";
    symlink "$HARNESSES" "$HOME/.config/harnesses"

    echo "${CYAN}:: Harness AGENTS.md - Claude Code${NORMAL}";
    symlink "$HARNESSES/AGENTS.md" "$HOME/.claude/CLAUDE.md"

    echo "${CYAN}:: Harness AGENTS.md - Kilo${NORMAL}";
    symlink "$HARNESSES/AGENTS.md" "$HOME/.config/kilo/AGENTS.md"

    remove_legacy_opencode_link

    echo "${CYAN}:: Claude Code - README.md${NORMAL}";
    symlink "$HARNESSES/claude/README.md" "$HOME/.claude/README.md"

    echo "${CYAN}:: Claude Code - keybindings.json${NORMAL}";
    symlink "$HARNESSES/claude/keybindings.json" "$HOME/.claude/keybindings.json"

    # Copied, not linked: local divergences (model, provider) live in the installed copy
    echo "${CYAN}:: Claude Code - settings.json${NORMAL}";
    copy_file "$HARNESSES/claude/settings.json" "$HOME/.claude/settings.json"

    echo "${CYAN}:: Kilo - kilo.jsonc${NORMAL}";
    copy_file "$HARNESSES/kilo/kilo.jsonc" "$HOME/.config/kilo/kilo.jsonc"

    echo "${CYAN}:: Kilo - kilo.jsonc${NORMAL}";
    copy_file "$HARNESSES/kilo/tui.json" "$HOME/.config/kilo/tui.json"

    echo "${CYAN}:: Claude Code - skills (shared)${NORMAL}";
    symlink "$HARNESSES/skills" "$HOME/.claude/skills"

    echo "${CYAN}:: Claude Code - scripts (shared)${NORMAL}";
    symlink "$HARNESSES/scripts" "$HOME/.claude/scripts"

    echo "${CYAN}:: Agents (shared) - Kilo${NORMAL}";
    sync_kilo_agents
    symlink "$KILO_AGENTS" "$HOME/.config/kilo/agents"

    echo "${CYAN}:: Agents (shared) - Claude Code${NORMAL}";
    symlink "$HARNESSES/agents" "$HOME/.claude/agents"

    echo "${CYAN}:: Kilo - plugins (shared)${NORMAL}";
    symlink "$HARNESSES/plugins" "$HOME/.config/kilo/plugins"

    # Kilo loads skills from ~/.config/kilo/skills/: link each shared skill in
    echo "${CYAN}:: Kilo - skills (shared)${NORMAL}";
    local skill_dir name
    for skill_dir in "$HARNESSES/skills"/*/; do
        name="$(basename "$skill_dir")"
        # synced/ is Claude's skill-sync output (gitignored), not a harness skill
        [[ "$name" != "synced" ]] || continue
        symlink "${skill_dir%/}" "$HOME/.config/kilo/skills/$name"
    done

    echo "${CYAN}:: Pruning stale links${NORMAL}";
    prune_stale_links "$HOME/.claude" "$HOME/.config/kilo" "$HOME/.config/kilo/skills"
}

# Pre-commit hook that blocks private site values (config/linux/etc/nas-mounts.conf, hostname) from being committed
install_git_hooks() {
    echo "${CYAN}:: Git hooks${NORMAL}";
    if [[ "$(git -C "$DOTFILES" config core.hooksPath 2>/dev/null || true)" == ".githooks" ]]; then
        echo "   ${YELLOW}SKIP: core.hooksPath already .githooks${NORMAL}";
    elif $DRY_RUN; then
        echo "   Would run: git -C $DOTFILES config core.hooksPath .githooks";
    else
        git -C "$DOTFILES" config core.hooksPath .githooks
        echo "   ${GREEN}OK: core.hooksPath = .githooks${NORMAL}";
    fi
}

install_tool() {
    local name="$1"
    local command="$2"
    local brew_pkg="$3"
    local apt_pkg="$4"

    echo "${CYAN}:: '$name'${NORMAL}";
    if command_exists "$command"; then
        echo "   ${YELLOW}SKIP: $name already installed${NORMAL}";
        return 0
    fi

    if is_macos; then
        if $DRY_RUN; then
            echo "   Would install: brew install $brew_pkg";
            return 0;
        fi
        if ! command_exists brew; then
            echo "   ${YELLOW}MANUAL: Homebrew not found. Install from https://brew.sh${NORMAL}";
            return 0;
        fi
        echo "   Installing $name..."
        brew install "$brew_pkg"
    else
        if $DRY_RUN; then
            echo "   Would install: sudo apt install $apt_pkg";
            return 0;
        fi
        if ! command_exists apt; then
            echo "   ${YELLOW}MANUAL: apt not found. Install $name with your package manager${NORMAL}";
            return 0;
        fi
        echo "   Installing $name..."
        sudo apt install -y "$apt_pkg"
    fi
    echo "   ${GREEN}OK: core.hooksPath = .githooks${NORMAL}";
}

# macOS ships bash 3.2 and the bash configs expect 5.x. install_tool can't do this: Apple's /bin/bash always passes
# its "is the command there" check, so look for Homebrew's own copy, in the same places as bashrc-darwin.
install_homebrew_bash() {
    local brew_cmd prefix

    echo "${CYAN}:: Homebrew bash${NORMAL}";
    brew_cmd="$(command -v brew || true)"
    for prefix in /opt/homebrew /usr/local; do
        [[ -z "$brew_cmd" && -x "$prefix/bin/brew" ]] && brew_cmd="$prefix/bin/brew"
    done
    if [[ -z "$brew_cmd" ]]; then
        echo "   ${YELLOW}MANUAL: Homebrew not found. Install from https://brew.sh${NORMAL}";
        return 0
    fi

    prefix="$("$brew_cmd" --prefix)"
    if [[ -x "$prefix/bin/bash" ]]; then
        echo "   ${YELLOW}SKIP: $prefix/bin/bash already installed${NORMAL}";
        return 0
    fi
    if $DRY_RUN; then
        echo "   Would install: brew install bash";
        return 0
    fi
    echo "   Installing bash..."
    "$brew_cmd" install bash
    echo "   ${GREEN}OK: $prefix/bin/bash installed${NORMAL}";
}

install_yazi() {
    local brew_pkgs=(yazi ffmpeg sevenzip jq poppler fd ripgrep fzf zoxide imagemagick)

    echo "${CYAN}:: yazi${NORMAL}";
    if command_exists yazi; then
        echo "   ${YELLOW}SKIP: yazi already installed${NORMAL}";
        return 0
    fi

    if is_macos; then
        if $DRY_RUN; then
            echo "   Would install: brew install ${brew_pkgs[*]}";
            return 0;
        fi
        if ! command_exists brew; then
            echo "   ${YELLOW}MANUAL: Homebrew not found. Install from https://brew.sh${NORMAL}";
            return 0;
        fi
        echo "   Installing yazi..."
        brew install "${brew_pkgs[@]}"
    else
        if $DRY_RUN; then
            echo "   Would install: cargo install --locked yazi-fm yazi-cli";
            return 0;
        fi
        if ! command_exists cargo; then
            echo "   ${YELLOW}MANUAL: Cargo not found. See https://yazi-rs.github.io/docs/installation${NORMAL}";
            return 0
        fi
        echo "   Installing yazi..."
        cargo install --locked yazi-fm yazi-cli
    fi
    echo "   ${GREEN}OK: yazi installed${NORMAL}";
}

# Download to a temp file first, so a failed download never leaves a partial zip in the cache
download() {
    local url="$1"
    local dest="$2"
    local partial="$dest.partial"

    # Explicit returns: callers use `if !download`, which turns off errexit inside this function
    if command_exists curl; then
        curl --fail --silent --show-error --location "$url" --output "$partial" || { rm -f "$partial"; return 1; }
    elif command_exists wget; then
        wget --quiet "$url" --output-document="$partial" || { rm -f "$partial"; return 1; }
    else
        echo "   ${RED}ERROR: Neither curl nor wget found${NORMAL}" >&2;
        return 1
    fi
    mv "$partial" "$dest"
}

install_nerd_font() {
    local font_url="https://github.com/ryanoasis/nerd-fonts/releases/latest/download/SourceCodePro.zip"
    local font_zip="$HOME/Downloads/SourceCodePro.zip"
    local font_dir="$HOME/.local/share/fonts"
    if is_macos; then
        font_dir="$HOME/Library/Fonts"
    fi

    echo "${CYAN}:: Nerd Font (SauceCodePro)${NORMAL}";
    if compgen -G "$font_dir/SauceCodePro*.ttf" >/dev/null; then
        echo "   ${YELLOW}SKIP: SauceCodePro Nerd Font already installed${NORMAL}";
        return 0
    fi
    if $DRY_RUN; then
        echo "   Would download and install SauceCodePro Nerd Font";
        return 0
    fi

    if [[ -f "$font_zip" ]]; then
        echo "   Using cached download from $font_zip"
    else
        echo "   Downloading SauceCodePro Nerd Font..."
        mkdir -p "$(dirname "$font_zip")"
        if ! download "$font_url" "$font_zip"; then
            echo "   ${YELLOW}MANUAL: Download from https://www.nerdfonts.com/font-downloads${NORMAL}";
            return 0
        fi
    fi

    local unpack_dir
    unpack_dir="$(mktemp -d)"
    # RETURN trap: clean up however this function exits
    trap 'rm -rf "$unpack_dir"; trap - RETURN' RETURN
    unzip -q "$font_zip" -d "$unpack_dir"

    mkdir -p "$font_dir"
    local installed=0 ttf dest
    for ttf in "$unpack_dir"/*.ttf; do
        [[ -f "$ttf" ]] || continue
        dest="$font_dir/$(basename "$ttf")"
        if [[ ! -f "$dest" ]]; then
            cp "$ttf" "$dest"
            installed=$(( installed + 1 ))
        fi
    done

    if ! is_macos && command_exists fc-cache; then
        fc-cache -f "$font_dir"
    fi

    if (( installed > 0 )); then
        echo "   ${GREEN}OK: Installed $installed font files${NORMAL}";
    else
        echo "   ${GREEN}OK: Font files already in place${NORMAL}";
    fi
}

install_debugpy() {
    echo "${CYAN}:: debugpy${NORMAL}";
    if ! command_exists conda; then
        echo "   ${YELLOW}SKIP: conda not found (install conda first, then re-run)${NORMAL}";
        return 0
    fi

    if conda list debugpy 2>/dev/null | grep -q debugpy; then
        echo "   ${YELLOW}SKIP: debugpy already installed${NORMAL}";
    elif $DRY_RUN; then
        echo "   Would install: conda pypi install debugpy";
    else
        echo "   Installing debugpy..."
        conda pypi install debugpy
        echo "   ${GREEN}OK: debugpy installed${NORMAL}";
    fi
}

install_tools() {
    heading="Installing Tools"
    echo ""
    echo "${MAGENTA}$heading${NORMAL}"
    echo "${MAGENTA}${heading//?/=}${NORMAL}"
    echo ""
    if is_macos; then
        install_homebrew_bash
    fi
    install_tool "Neovim" "nvim" "neovim" "neovim"
    install_tool "Git" "git" "git" "git"
    install_tool "Python" "python3" "python" "python3"
    install_yazi
    install_tool "Eza" "eza" "eza" "eza"
    install_tool "Starship" "starship" "starship" "starship"
    install_nerd_font
    install_debugpy
}

# ---------- NAS backups (Linux, --system) ----------

# Copy of a template with @BACKUP_MOUNT@, @BACKUP_MOUNT_UNIT@ and @HOSTNAME@ filled in; prints its path
render_template() {
    local source="$1" backup_mount="$2" rendered
    rendered="$(mktemp)"
    sed -e "s|@BACKUP_MOUNT_UNIT@|$(systemd-escape --path --suffix=mount "$backup_mount")|g" \
        -e "s|@BACKUP_MOUNT@|$backup_mount|g" \
        -e "s|@HOSTNAME@|$(uname -n)|g" "$source" >"$rendered"
    printf '%s\n' "$rendered"
}

# NAS mounts + borgmatic backups. Packages and one-time steps: config/linux/etc/README.md
# Site values come from config/linux/etc/nas-mounts.conf (git-ignored; template config/linux/etc/nas-mounts.conf.example)
install_nas_backup() {
    echo "${CYAN}:: NAS mounts + backups (borgmatic)${NORMAL}";
    local conf="$LINUX/etc/nas-mounts.conf"
    if [[ ! -f "$conf" ]]; then
        echo "   ${YELLOW}MANUAL: create $conf from config/linux/etc/nas-mounts.conf.example, then run this again (config/linux/etc/README.md)${NORMAL}";
        return 0
    fi
    install_root_file "$conf" /etc/nas-mounts.conf 644
    install_root_file "$LINUX/etc/NetworkManager/dispatcher.d/50-nas-mounts" \
        /etc/NetworkManager/dispatcher.d/50-nas-mounts 755
    install_root_file "$LINUX/etc/systemd/system/nas-mounts-watch.service" \
        /etc/systemd/system/nas-mounts-watch.service 644
    install_root_file "$LINUX/usr/local/bin/nas-mount" /usr/local/bin/nas-mount 755

    # Subshell: the config only sets variables
    local backup_mount
    # shellcheck source=/dev/null
    backup_mount="$(BACKUP_MOUNT="" && source "$conf" && printf '%s' "$BACKUP_MOUNT")"
    if [[ -n "$backup_mount" ]]; then
        local rendered_config rendered_service
        rendered_config="$(render_template "$LINUX/etc/borgmatic/config.yaml" "$backup_mount")"
        rendered_service="$(render_template "$LINUX/etc/systemd/system/borgmatic-nas.service" "$backup_mount")"
        install_root_file "$rendered_config" /etc/borgmatic/config.yaml 600
        install_root_file "$rendered_service" /etc/systemd/system/borgmatic-nas.service 644
        rm --force "$rendered_config" "$rendered_service"
        install_root_file "$LINUX/etc/systemd/system/borgmatic-nas.timer" \
            /etc/systemd/system/borgmatic-nas.timer 644
        local helper
        for helper in due.sh run.sh notify.sh; do
            install_root_file "$LINUX/usr/local/lib/borgmatic-nas/$helper" \
                "/usr/local/lib/borgmatic-nas/$helper" 755
        done
    else
        echo "   ${YELLOW}SKIP: backups: BACKUP_MOUNT is empty in $conf${NORMAL}";
    fi

    # pre-down.d entries run before the link drops; relative target stays valid if /etc is moved/mounted
    local pre_down_link=/etc/NetworkManager/dispatcher.d/pre-down.d/50-nas-mounts
    if [[ "$(readlink "$pre_down_link" 2>/dev/null || true)" == "../50-nas-mounts" ]]; then
        echo "   ${YELLOW}SKIP: $pre_down_link already linked${NORMAL}";
    elif $DRY_RUN; then
        echo "   Would link: $pre_down_link -> ../50-nas-mounts";
    else
        mkdir --parents "$(dirname "$pre_down_link")"
        ln --symbolic --force --no-dereference ../50-nas-mounts "$pre_down_link"
        echo "   ${GREEN}OK: $pre_down_link -> ../50-nas-mounts${NORMAL}";
    fi

    if $DRY_RUN; then
        echo "   Would run: systemctl daemon-reload";
        echo "   Would run: systemctl enable NetworkManager-dispatcher.service borgmatic-nas.service borgmatic-nas.timer";
        echo "   Would run: systemctl enable nas-mounts-watch.service && systemctl restart nas-mounts-watch.service";
    else
        systemctl daemon-reload
        systemctl enable --now NetworkManager-dispatcher.service
        [[ -n "$backup_mount" ]] && systemctl enable borgmatic-nas.service borgmatic-nas.timer
        # restart, not --now: a running watcher keeps the old script until it restarts
        systemctl enable nas-mounts-watch.service
        systemctl restart nas-mounts-watch.service
        echo "   ${GREEN}OK: units enabled${NORMAL}";
    fi

    # The timer starts only once setup is finished, so it never runs against a missing passphrase
    if [[ -z "$backup_mount" ]]; then
        return 0
    elif [[ ! -f /etc/borgmatic/passphrase ]]; then
        echo "   ${YELLOW}MANUAL: finish the one-time setup in config/linux/etc/README.md (NAS squash, passphrase, repository)${NORMAL}";
    elif $DRY_RUN; then
        echo "   Would run: systemctl start borgmatic-nas.timer";
    else
        systemctl start borgmatic-nas.timer
    fi
}

# HDMI/USB KVM: switching away drops the monitor, so the closed lid would suspend. Stay awake on AC; config/linux/etc/README.md
install_kvm_lid() {
    echo "${CYAN}:: KVM lid switch (logind)${NORMAL}";
    install_root_file "$LINUX/etc/systemd/logind.conf.d/50-kvm-lid.conf" \
        /etc/systemd/logind.conf.d/50-kvm-lid.conf 644
    # Restarting logind would end the session; HUP reloads its config in place
    echo "   ${YELLOW}MANUAL: apply now with: sudo systemctl kill -s HUP systemd-logind (or reboot)${NORMAL}";
}

print_summary() {
    echo ""
    echo "${GREEN}Installation complete!${NORMAL}"
    if $SYSTEM; then
        echo "${GREEN}Config installed to $CONFIG_BASE (available to all users)${NORMAL}"
    fi
    echo ""
    echo "${CYAN}Next steps:${NORMAL}"
    echo "  1. Restart terminal to apply font changes"
    echo "  2. Open Neovim and run :Mason to install LSP servers"
    if ! $SYSTEM; then
        echo ""
        echo "${CYAN}For all users (admin/root):${NORMAL}"
        echo "  Run: sudo bash install.sh --system"
    fi
}

main() {
    parse_args "$@"
    print_banner
    prompt_overwrite
    readonly FORCE DRY_RUN SKIP_TOOLS UPDATE SYSTEM CONFIG_BASE

    install_app_configs
    if ! $SYSTEM; then
        install_user_configs
        install_harness_configs
        install_git_hooks
    fi
    if ! $SKIP_TOOLS && ! $UPDATE; then
        install_tools
    fi
    if $SYSTEM && ! is_macos && command_exists systemctl; then
        install_nas_backup
        install_kvm_lid
    fi
    print_summary
}

main "$@"
