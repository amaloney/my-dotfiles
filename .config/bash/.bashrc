# ======================================================================================================================
# ~/.bashrc
# ======================================================================================================================
# Environment and PATH come first so non-interactive shells (`bash -lc`, IDEs) still get them; everything after the
# interactive guard is for interactive shells only.

# shared bash functions (append_path/prepend_path are needed by ~/.bashrc-local and the PATH section)
[[ -f ~/.bashrc-functions ]] &&
    source ~/.bashrc-functions

# Claude Code privacy/credential-scrub settings; resolved next to the real (symlinked) .bashrc
BASH_CONFIG_DIR="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
[[ -f $BASH_CONFIG_DIR/claude-code-privacy.sh ]] &&
    source "$BASH_CONFIG_DIR/claude-code-privacy.sh"
unset BASH_CONFIG_DIR

# readline configuration
export INPUTRC=$HOME/.inputrc

# pager and editor environment variables
export EDITOR=nvim
export MANPAGER="nvim +Man!"
export PAGER=less
export VISUAL=nvim

# prevent conda from modifying prompt (let starship handle it)
export CONDA_CHANGEPS1=false

# PATH updates
CARGO_HOME=$HOME/.cargo
LOCAL_HOME=$HOME/.local
MINICONDA=$HOME/miniconda3
GEM_HOME=""
if command -v ruby &>/dev/null; then
    GEM_HOME="$(ruby -e 'puts Gem.user_dir')"
fi

# macOS
if [[ $OSTYPE == darwin* ]]; then
    # turn off brew analytics
    export HOMEBREW_NO_ANALYTICS=1

    # choose the shell from brew
    export SHELL=/opt/homebrew/bin/bash

    # Make ls more sane
    export LSCOLORS=GxFxCxDxBxegedabagaced

    # flags
    export CPPFLAGS="-I/opt/homebrew/include"
    export LDFLAGS="-L/opt/homebrew/lib"

    # PATH
    HOMEBREW=/opt/homebrew
    prepend_path "$HOMEBREW/bin:$HOMEBREW/sbin"
    PERL="/opt/homebrew/Cellar/perl/5.42.2"
    prepend_path "$PERL/bin"
fi

# Linux
if [[ $OSTYPE == linux* ]]; then
    # PATH
    # TEX_HOME=/usr/local/texlive/2025/bin/x86_64-linux
    # append_path $TEX_HOME

    # XDG_DATA_DIRS/XDG_CONFIG_DIRS are left to the system so flatpak/snap entries survive; user folders such as
    # Desktop and Downloads belong in ~/.config/user-dirs.dirs.
    export SHELL=/usr/bin/bash
    export XDG_CACHE_HOME=$HOME/.cache
    export XDG_CONFIG_HOME=$HOME/.config
    export XDG_DATA_HOME=$HOME/.local/share
    export XDG_STATE_HOME=$HOME/.local/state
fi

append_path "$CARGO_HOME"/bin
append_path "$LOCAL_HOME"/bin
[[ -n $GEM_HOME ]] &&
    append_path "$GEM_HOME"/bin
export PATH

# stop here for non-interactive shells (scp, rsync, `ssh host cmd`): no output, no slow init
[[ $- != *i* ]] && return

# local machine bash preferences
[[ -f ~/.bashrc-local ]] &&
    source ~/.bashrc-local

# conda functions
[[ -f ~/useful-conda-functions ]] &&
    source ~/useful-conda-functions

# bash completion(s)
[[ $OSTYPE == darwin* && -r /opt/homebrew/etc/profile.d/bash_completion.sh ]] &&
    source /opt/homebrew/etc/profile.d/bash_completion.sh
# git
[[ -f /usr/share/bash-completion/completions/git ]] &&
    source /usr/share/bash-completion/completions/git
[[ -f /usr/share/git/completion/git-prompt.sh ]] &&
    source /usr/share/git/completion/git-prompt.sh

# bash alias(es)
[[ -f ~/.bash-aliases ]] &&
    source ~/.bash-aliases

# bash history
export HISTCONTROL=ignoreboth:erasedups
export HISTFILE=~/.bash_history
export HISTFILESIZE=-1
export HISTSIZE=-1
export HISTTIMEFORMAT="%F %T "
# history is unlimited, so keep commands that inline credentials out of it
export HISTIGNORE='*PASSWORD=*:*PASSWD=*:*TOKEN=*:*SECRET=*:*_KEY=*:*password=*:*token=*:*[Bb]earer *'
shopt -s histappend

# check the window size after each command and, if necessary, update the values of LINES and COLUMNS.
shopt -s checkwinsize

# conda
if __conda_setup="$("$MINICONDA/bin/conda" shell.bash hook 2>/dev/null)"; then
    eval "$__conda_setup"
elif [[ -f $MINICONDA/etc/profile.d/conda.sh ]]; then
    source "$MINICONDA/etc/profile.d/conda.sh"
else
    prepend_path "$MINICONDA/bin"
fi
unset __conda_setup

# direnv
if command -v direnv &>/dev/null; then
    eval "$(direnv hook bash)"
fi

# start starship
if command -v starship &>/dev/null; then
    export STARSHIP_CONFIG=$HOME/.config/starship.toml
    eval "$(starship init bash)"
fi
