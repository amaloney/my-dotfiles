# ======================================================================================================================
# ~/.bashrc
# ======================================================================================================================
# Shared by macOS and Linux. A setting that only works on one of them goes in .bashrc-darwin or .bashrc-linux.
# Environment and PATH come first so non-interactive shells (`bash -lc`, IDEs) get them too.

# defines append_path and prepend_path, used below and in the OS files
[[ -r ~/.bashrc-functions ]] &&
    source ~/.bashrc-functions

# Set on macOS too, because install.sh links configs into ~/.config there. Values already set (e.g. by direnv) win.
# XDG_DATA_DIRS and XDG_CONFIG_DIRS are left to the system so flatpak/snap entries survive. User folders such as
# Desktop and Downloads belong in ~/.config/user-dirs.dirs.
export XDG_CACHE_HOME=${XDG_CACHE_HOME:-$HOME/.cache}
export XDG_CONFIG_HOME=${XDG_CONFIG_HOME:-$HOME/.config}
export XDG_DATA_HOME=${XDG_DATA_HOME:-$HOME/.local/share}
export XDG_STATE_HOME=${XDG_STATE_HOME:-$HOME/.local/state}

# ~/.bashrc is a symlink; the files sourced here sit next to the real one. macOS before 12.3 has no `readlink -f`.
# A relative result is ignored: it would source files from whatever folder the shell starts in.
BASH_CONFIG_DIR="$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null || readlink "${BASH_SOURCE[0]}" 2>/dev/null)"
BASH_CONFIG_DIR="${BASH_CONFIG_DIR%/*}"
BASH_OS_CONFIG=""
if [[ $BASH_CONFIG_DIR == /* ]]; then
    [[ -r $BASH_CONFIG_DIR/claude-code-privacy.sh ]] &&
        source "$BASH_CONFIG_DIR/claude-code-privacy.sh"

    case $OSTYPE in
    darwin*) BASH_OS_CONFIG=$BASH_CONFIG_DIR/.bashrc-darwin ;;
    linux*) BASH_OS_CONFIG=$BASH_CONFIG_DIR/.bashrc-linux ;;
    esac
    [[ -r $BASH_OS_CONFIG ]] &&
        source "$BASH_OS_CONFIG"
fi
unset BASH_CONFIG_DIR BASH_OS_CONFIG

# after the OS file, so a Homebrew ruby is found
append_path "$HOME/.cargo/bin"
append_path "$HOME/.local/bin"
if command -v ruby &>/dev/null; then
    GEM_USER_DIR="$(ruby -e 'puts Gem.user_dir' 2>/dev/null)"
    [[ -n $GEM_USER_DIR ]] &&
        append_path "$GEM_USER_DIR/bin"
    unset GEM_USER_DIR
fi
export PATH

# pointing INPUTRC at a missing file would hide the system-wide /etc/inputrc
[[ -r ~/.inputrc ]] &&
    export INPUTRC=$HOME/.inputrc

if command -v nvim &>/dev/null; then
    export EDITOR=nvim
    export MANPAGER="nvim +Man!"
else
    export EDITOR=vi
fi
export PAGER=less
export VISUAL=$EDITOR

# explicit because eza's default folder differs on macOS
export EZA_CONFIG_DIR=$XDG_CONFIG_HOME/eza

# stop here for non-interactive shells (scp, rsync, `ssh host cmd`): no output, no slow init
[[ $- != *i* ]] && return

# settings for this machine only, not in the repo
[[ -r ~/.bashrc-local ]] &&
    source ~/.bashrc-local

[[ -r ~/useful-conda-functions ]] &&
    source ~/useful-conda-functions

[[ -r ~/.bash-aliases ]] &&
    source ~/.bash-aliases

# exported so a nested `bash --norc` does not cut the history file down to its default 500 lines
export HISTCONTROL=ignoreboth:erasedups
export HISTFILE=~/.bash_history
if ((BASH_VERSINFO[0] * 100 + BASH_VERSINFO[1] >= 403)); then
    export HISTFILESIZE=-1
    export HISTSIZE=-1
else
    # -1 means unlimited only from bash 4.3; macOS ships 3.2
    export HISTFILESIZE=1000000
    export HISTSIZE=1000000
fi
export HISTTIMEFORMAT="%F %T "
# History is unlimited, so keep commands that inline credentials out of it. The PowerShell profile has the same filter.
# Patterns are separated by `:`, so none can contain one: `*://*` would turn into `*` and drop every command.
HISTIGNORE='*[Pp][Aa][Ss][Ss]*=*:*[Tt][Oo][Kk][Ee][Nn]*=*:*[Ss][Ee][Cc][Rr][Ee][Tt]*=*:*_[Kk][Ee][Yy]=*'
HISTIGNORE+=':*--*password *:*--*token *:*--*secret *:*[Bb]earer *:*[Aa]uthorization*'
# user:password@host in a URL, and curl's login option
HISTIGNORE+=':*//*@*:*curl* -u*:*curl* --user *'
export HISTIGNORE
shopt -s histappend

# update LINES and COLUMNS after each command, in case the window was resized
shopt -s checkwinsize

MINICONDA=$HOME/miniconda3
if __conda_setup="$("$MINICONDA/bin/conda" shell.bash hook 2>/dev/null)"; then
    eval "$__conda_setup"
elif [[ -r $MINICONDA/etc/profile.d/conda.sh ]]; then
    source "$MINICONDA/etc/profile.d/conda.sh"
elif [[ -d $MINICONDA/bin ]]; then
    prepend_path "$MINICONDA/bin"
fi
unset __conda_setup

if command -v direnv &>/dev/null; then
    eval "$(direnv hook bash)"
fi

if command -v starship &>/dev/null; then
    export STARSHIP_CONFIG=$HOME/.config/starship.toml
    eval "$(starship init bash)"
fi
