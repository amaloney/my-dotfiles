# my-dotfiles

Settings for my macOS, Linux and Windows machines, and the harness my AI coding agents share.

## Install

```bash
./install.sh --dry-run # show what would change
./install.sh           # link settings, then install missing tools
./install.sh --update  # settings only; run it after every `git pull`
```

On Windows: `powershell -ExecutionPolicy Bypass -File install.ps1`, with `-DryRun` or `-Update`.

Files you already have are kept. Links into this repo are updated when a file moves here.

## Where things are

| Folder                      | Holds                                                                      |
| --------------------------- | -------------------------------------------------------------------------- |
| `config/shared/`            | Settings used on two or more systems                                       |
| `config/linux/`             | `etc/` and `usr/` (installed as root), `local/` (scripts, GNOME, Nautilus) |
| `config/macos/`             | macOS only                                                                 |
| `config/windows/`           | Windows only; `vdi/setup.ps1` sets up a virtual desktop on its own         |
| `harnesses/`                | Skills, agents, hooks and scripts for Claude Code and Kilo                 |
| `home-lab/`, `projects/`    | Private notes and side projects; git ignores them                          |
| `third-party/`, `.harness/` | Other people's code and agent working files; git ignores them              |

**Adding a tool:** used on one system, it goes in that system's folder. Used on two or more, it goes in `shared/`, with
any per-system files beside it, as `shared/bash/.bashrc-linux` is. Then add it to `install.sh` or `install.ps1`.

## Related

- [NAS mounts and backups on Linux](config/linux/etc/README.md)
- [How the agent harness works](harnesses/README.md)
- `code-index`, the code search the agents use, is a separate repo. Clone it beside this one, then run
  `make code-index-package`.
