# conda 26.10.0 configuration options

## Channel configuration

<!-- prettier-ignore-start -->
| Option | Type | Default | Allowed values | What it does |
| ------ | ---- | ------- | -------------- | ------------ |
| `channels` (alias `channel`) | list | empty | channel names or URLs | Channels searched for install, search and update operations. |
| `channel_alias` | string | `https://conda.anaconda.org` | URL | Prefix added to bare channel names. |
| `channel_settings` | list of maps | empty | each item needs a `channel` key (channel name, multichannel name, URL or glob-style URL pattern) plus the settings to override | Overrides settings for a single channel. Supported overrides are the auth-related plugin settings and `exclude_newer`. |
| `default_channels` | list | `https://repo.anaconda.com/pkgs/main`, `https://repo.anaconda.com/pkgs/r`; Windows also adds `https://repo.anaconda.com/pkgs/msys2` | channel names or URLs | Members of the `defaults` multichannel. `custom_multichannels.defaults` overrides it. |
| `override_channels_enabled` | bool | `true` | `true`, `false` | Permit the `--override-channels` flag. |
| `allowlist_channels` (alias `whitelist_channels`) | list | empty | channel names | Exclusive list of channels allowed on the system. Any other channel is an error. Include `local` if `--use-local` should work. Empty means no restriction. |
| `denylist_channels` | list | empty | channel names | Channels that are an error to use. Leave `local` out of the list if conda-build channels should work with `--use-local`. Empty means no restriction. |
| `custom_channels` | map | `pkgs/pro: https://repo.anaconda.com` | channel name to location | Overrides `channel_alias` for a named channel. The channel name is not part of the location. |
| `custom_multichannels` | map of lists | empty | multichannel name to list of channel names or URLs | Defines metachannels. `local` is reserved. Takes precedence over `default_channels` for `defaults`. |
| `migrated_channel_aliases` | list | empty | previous `channel_alias` URLs | Earlier alias values, useful when moving between Anaconda Repository instances. |
| `migrated_custom_channels` | map | empty | channel name to previous location | Previous locations of custom channels. |
| `add_anaconda_token` (alias `add_binstar_token`) | bool | `true` | `true`, `false` | After `anaconda login`, applies the matching private token to reach private packages and channels. |
| `allow_non_channel_urls` | bool | `false` | `true`, `false` | Warn instead of failing when a channel URL is not valid. |
| `repodata_fns` | list | `current_repodata.json`, `repodata.json` | repodata file names | Files tried in order. The default tries the latest-versions subset first, then the full index. |
| `use_only_tar_bz2` | bool | unset | `true`, `false` | Download only `.tar.bz2` packages. Forced to `true` when conda-build older than 3.18.3 is installed. |
| `repodata_threads` | int | unset (shown as 0) | integer | Threads for downloading and reading repodata. Unset uses the default thread pool. |
| `fetch_threads` | int | unset (shown as 0) | integer | Threads for downloading packages. |
| `experimental` | list | empty | feature names | Experimental features to enable. |
| `no_lock` | bool | `false` | `true`, `false` | Disable the index cache lock. |
| `repodata_use_zst` | bool | `true` | `true`, `false` | When `false`, skip the check for `repodata.json.zst` and use `repodata.json` only. |
| `repodata_use_shards` | bool | `true` | `true`, `false` | Use sharded repodata (CEP 16) when a channel provides it. |
<!-- prettier-ignore-end -->

## Basic configuration

<!-- prettier-ignore-start -->
| Option | Type | Default | Allowed values | What it does |
| ------ | ---- | ------- | -------------- | ------------ |
| `envs_dirs` (alias `envs_path`) | list | empty | directory paths (in an environment variable, joined by the platform path separator) | Directories searched for named environments. A new named environment goes in the first writable one. |
| `pkgs_dirs` | list | empty | directory paths | Directories packages are linked from at install time. Packages not available locally are downloaded and extracted into the first writable directory. |
| `default_threads` | int | unset (shown as 0) | integer | Default thread count for parallel operations. The more specific `repodata_threads`, `verify_threads` and `execute_threads` settings take over where set. |
| `preview` | list | empty | preview feature names | Preview features to opt into. |
<!-- prettier-ignore-end -->

## Network configuration

<!-- prettier-ignore-start -->
| Option | Type | Default | Allowed values | What it does |
| ------ | ---- | ------- | -------------- | ------------ |
| `client_ssl_cert` (alias `client_cert`) | string | unset | file path | One file holding a private key and certificate (such as a `.pem`). Alternatively use it with `client_ssl_cert_key` for separate files. |
| `client_ssl_cert_key` (alias `client_cert_key`) | string | unset | file path | Matching key file, used together with `client_ssl_cert`. |
| `local_repodata_ttl` | bool or int | `1` | `false` or `0`, `true` or `1`, or a number of seconds | `false` or `0` always fetches remote repodata (HTTP 304 respected). `true` or `1` respects the Cache-Control max-age header. Any other positive integer is seconds to cache repodata locally. |
| `offline` | bool | `false` | `true`, `false` | Restrict conda to cached downloads and `file://` URLs. |
| `proxy_servers` | map | empty | scheme or scheme://hostname to `scheme://[user:password@]host[:port]` | Proxy settings. A scheme key matches every request to that scheme, a scheme://hostname key matches that host. Credentials enable HTTP Basic Auth. |
| `remote_connect_timeout_secs` | float | `9.15` | seconds | How long conda waits to establish a connection to a remote URL. |
| `remote_max_retries` | int | `3` | integer | Maximum retries per HTTP connection. |
| `remote_backoff_factor` | int | `1` | integer | Factor that sets the wait between HTTP retry attempts. |
| `remote_read_timeout_secs` | float | `60.0` | seconds | How long conda waits for a response after sending a request. |
| `ssl_verify` (alias `verify_ssl`) | bool or string | `true` | `true`, `false`, a CA bundle file path, a directory of trusted CA certificates, or `truststore` | Certificate verification for HTTPS. `false` disables it. `truststore` uses the operating system certificate store. |
<!-- prettier-ignore-end -->

## Solver configuration

<!-- prettier-ignore-start -->
| Option | Type | Default | Allowed values | What it does |
| ------ | ---- | ------- | -------------- | ------------ |
| `solver` (alias `experimental_solver`) | string | `rattler` in 26.10.0 (was `libmamba` in 26.1) | `rattler`, `libmamba`, `pycosat`, `classic` (alias of `pycosat`) | Chooses the solver that turns requested packages into specs to add or remove. An explicit setting is kept across upgrades. |
| `aggressive_update_packages` | list | `ca-certificates`, `certifi`, `openssl` | package names | Packages that, when installed, are always updated to the latest possible version. |
| `auto_update_conda` (alias `self_update`) | bool | `true` | `true`, `false` | Update conda automatically when a newer or higher-priority version is found. |
| `channel_priority` | string | `flexible` | `strict`, `flexible`, `disabled`; `true` is an alias of `flexible` | `strict` ignores lower-priority channels for a package found in a higher one. `flexible` lets the solver reach into lower channels to avoid unsatisfiable errors. `disabled` picks by version and uses channel order only to break ties. |
| `create_default_packages` | list | empty | package specs | Packages added to every newly created environment. |
| `disallowed_packages` (alias `disallow`) | list | empty | package specs | Specs that may not be installed. The default allows all packages. |
| `force_reinstall` | bool | `false` | `true`, `false` | Uninstall and reinstall user-requested packages even if they are already present. |
| `pinned_packages` | list | empty | package specs | Specs pinned for every environment resolution. Marked BETA, so behavior may change. |
| `prefix_data_interoperability` (alias `pip_interop_enabled`) | bool | `false` | `true`, `false` | Lets plugins help conda interact with packages not installed by conda. |
| `track_features` | list | empty | feature names | Features tracked by default, similar to adding an entry to `create_default_packages`. |
| `add_pip_as_python_dependency` | bool | `true` | `true`, `false` | Add pip as a dependency of python, so pip is installed whenever python is. |
| `exclude_newer` (alias `cooldown`) | string | empty (disabled) | a duration (`7d`, `3d12h`, `1w`, `P7D`), an ISO 8601 date, an RFC 3339 timestamp, or seconds; `0` means no delay | Excludes packages published more recently than the threshold. Date-only values mean the start of the next day in UTC. Packages with no timestamp are kept. Per-channel cutoffs go in `channel_settings`. |
| `exclude_newer_package` (alias `cooldown_exclude`) | map | empty | package name to a duration, a timestamp, or `false` | Per-package overrides of `exclude_newer`. `false` exempts the package, for example `openssl: false` or `numpy: 30d`. |
<!-- prettier-ignore-end -->

## Package linking and install-time configuration

<!-- prettier-ignore-start -->
| Option | Type | Default | Allowed values | What it does |
| ------ | ---- | ------- | -------------- | ------------ |
| `allow_softlinks` | bool | `false` | `true`, `false` | `true` uses hard links where possible and symlinks when hard links are not possible, such as across filesystems. `false` copies files instead of symlinking. Packages can override it with `no_link`. |
| `always_copy` (alias `copy`) | bool | `false` | `true`, `false` | Prefer copying files into a prefix over hard-linking. |
| &#32;(alias `softlink`) | bool | `false` | `true`, `false` | Prefer symlinks into the package cache over hard links. Can corrupt long-lived environments, because cache contents can be replaced or erased by operations in other environments. |
| `path_conflict` | string | `clobber` | `clobber`, `warn`, `prevent` | How conda handles overlapping paths during create, install or update. The `--clobber` flag or `clobber` setting overrides `prevent`. |
| `rollback_enabled` | bool | `true` | `true`, `false` | Revert disk changes if an error occurs during an unlink/link transaction. |
| `safety_checks` | string | `warn` | `enabled`, `warn`, `disabled` | Enforce available safety guarantees during package installation. |
| `extra_safety_checks` | bool | `false` | `true`, `false` | Spend extra time validating package contents, currently by running sha256 verification on every file during installation. |
| `signing_metadata_url_base` | string | unset | URL | Base URL for trust metadata updates (`*.root.json`, `key_mgr.json`) used to verify metadata and, eventually, package signatures. |
| `shortcuts` | bool | `true` | `true`, `false` | Let packages create OS-specific shortcuts, such as Windows Start Menu entries, at install time. |
| `shortcuts_only` | list | empty | package names | Create shortcuts only for these packages. |
| `non_admin_enabled` | bool | `true` | `true`, `false` | Let non-privileged users complete create, install, update and remove operations. |
| `separate_format_cache` | bool | `false` | `true`, `false` | Treat `.tar.bz2` and `.conda` packages with similar file names as different in the package cache. |
| `verify_threads` | int | unset (shown as 0) | integer | Threads for the transaction verification step. Unset means 1. |
| `execute_threads` | int | unset (shown as 0) | integer | Threads for the unlink/link transaction. Unset means 1. The step is I/O limited, so more threads may help little. |
<!-- prettier-ignore-end -->

## Conda-build configuration

<!-- prettier-ignore-start -->
| Option | Type | Default | Allowed values | What it does |
| ------ | ---- | ------- | -------------- | ------------ |
| `bld_path` | string | empty | directory path | Where conda-build puts built packages, also used to build the `local` multichannel. `croot` wins if both are set. |
| `croot` | string | empty | directory path | Same purpose as `bld_path`, and takes precedence over it. |
| `anaconda_upload` (alias `binstar_upload`) | bool | unset | `true`, `false` | Automatically upload packages built with `conda build` to anaconda.org. |
| `conda_build` (alias `conda-build`) | map | empty | key-value pairs | General configuration parameters for conda-build. |
<!-- prettier-ignore-end -->

## Output, prompt and flow control

<!-- prettier-ignore-start -->
| Option | Type | Default | Allowed values | What it does |
| ------ | ---- | ------- | -------------- | ------------ |
| `always_yes` (alias `yes`) | bool | unset | `true`, `false` | Answer yes whenever asked to proceed, such as during `conda install`. |
| `auto_activate` (alias `auto_activate_base`) | bool | `true` | `true`, `false` | Activate `default_activation_env` automatically during shell initialization. |
| `default_activation_env` | string | `base` | environment name | Environment activated on startup when `auto_activate` is true, and when `conda activate` gets no argument. |
| `auto_stack` | int | `0` | `0` or `false` to disable, `1` or `true` for one level, or a higher level | Implicitly use `--stack` on activate while the nesting level (`CONDA_SHLVL`) is at or below this value. |
| `changeps1` | bool | `true` | `true`, `false` | On activate, change the prompt (`$PS1`) to include the active environment. |
| `env_prompt` | string | ` ({default_env})  ` | template using `{prefix}`, `{name}`, `{default_env}` | Prompt template. `{prefix}` is the full path, `{name}` its basename, and `{default_env}` is the name for named environments or else the path. Uses Python `str.format()`. |
| `json` | bool | `false` | `true`, `false` | Write all stdout output as structured JSON. |
| `console` | string | `classic` | `classic`, `json` | Backend used to render normal console output. |
| `notify_outdated_conda` | bool | `true` | `true`, `false` | Notify when a newer conda exists during create, install, update or remove. |
| `quiet` | bool | `false` | `true`, `false` | Disable the progress bar and other output. |
| `report_errors` | bool | unset | `true`, `false` | Opt in or out of anonymous error reports (stack trace plus `conda info` output) sent to core maintainers. |
| `show_channel_urls` | bool | unset | `true`, `false` | Show channel URLs when displaying what will be downloaded. |
| `list_fields` | list | `name`, `version`, `build`, `channel_name` | column names | Columns reported by `conda list`. |
| `verbosity` (alias `verbose`) | int | `0` | `0` warn, `1` info, `2` debug, `3` trace | Output log level. |
| `unsatisfiable_hints` | bool | `true` | `true`, `false` | Find conflicting packages when an install fails. |
| `unsatisfiable_hints_check_depth` | int | `2` | integer | How many levels deep to search for unsatisfiable dependencies. Lower is faster, higher is more complete. The code default is 2; the description string in the source says 3, which is stale. |
| `number_channel_notices` | int | `5` | integer, `0` to suppress | Channel notices shown after install, create, update, `env create` and `env update`. |
| `envvars_force_uppercase` | bool | `true` | `true`, `false` | Force uppercase for new environment variable names. |
| `export_platforms` (alias `extra_platforms`) | list | empty | platform names such as `linux-64`, `osx-64`, `win-64` | Extra platforms for export. The current platform is always included. |
| `override_virtual_packages` (alias `virtual_packages`) | map | empty | virtual package name to value | Override values for virtual packages. |
<!-- prettier-ignore-end -->

## Plugin and experimental settings

<!-- prettier-ignore-start -->
| Option | Type | Default | Allowed values | What it does |
| ------ | ---- | ------- | -------------- | ------------ |
| `no_plugins` | bool | `false` | `true`, `false` | Disable all currently registered plugins except conda's built-in ones. In 26.10.0 the `--enable-plugins` option can keep chosen plugins on while this is set. |
| `environment_specifier` (alias `env_spec`) | string | unset | name of an environment specifier plugin | Experimental, so expect changes across minor releases. Names the specifier plugin to use. If unset, conda tries to detect one. |
<!-- prettier-ignore-end -->

## CLI-only and hidden settings

conda's `category_map` lists 27 more settings that `conda config --describe` does not print: 10 CLI-only and 17 hidden.
The source has no description text for most of them, so the "What it does" column is read from the setting's name, its
code comments and where conda uses it. Treat the hidden ones as internal; they can change without notice.

### CLI-only settings (10)

These are normally set by command-line flags for a single run rather than in `.condarc`.

<!-- prettier-ignore-start -->
| Option | Type | Default | Allowed values | What it does |
| ------ | ---- | ------- | -------------- | ------------ |
| `deps_modifier` | enum | `not_set` | `not_set`, `no_deps`, `only_deps` | Changes how dependencies are handled: skip them (`no_deps`, the `--no-deps` flag) or install only them (`only_deps`, `--only-deps`). |
| `update_modifier` | enum | `update_specs` | `specs_satisfied_skip_solve`, `freeze_installed`, `update_deps`, `update_specs`, `update_all` | How much of an existing environment the solver may change. `freeze_installed` is the `--freeze-installed` / `--no-update-deps` behavior, `update_deps` is `--update-deps`, and `update_all` is `--update-all`. |
| `force` | bool | `false` | `true`, `false` | The `--force` flag: proceed past safety checks. |
| `force_remove` | bool | `false` | `true`, `false` | The `--force` flag of `conda remove`: remove packages without checking dependents. |
| `clobber` | bool | `false` | `true`, `false` | Allow a package to overwrite files that belong to another package. |
| `dry_run` | bool | `false` | `true`, `false` | Solve and report what would happen without changing anything. |
| `download_only` | bool | `false` | `true`, `false` | Solve an environment and fill the package caches, then exit before unlinking. |
| `ignore_pinned` | bool | `false` | `true`, `false` | Ignore pinned specs, including `pinned_packages` and the environment's `conda-meta/pinned` file. |
| `use_index_cache` | bool | `false` | `true`, `false` | Use the cached channel index files even if they have expired. |
| `use_local` | bool | `false` | `true`, `false` | Also search the local conda-build channel (the `--use-local` flag). |
<!-- prettier-ignore-end -->

### Hidden and undocumented settings (17)

<!-- prettier-ignore-start -->
| Option | Type | Default | Allowed values | What it does |
| ------ | ---- | ------- | -------------- | ------------ |
| `allow_cycles` | bool | `true` | `true`, `false` | Allow cyclical dependencies, or raise an error when `false`. |
| `allow_conda_downgrades` | bool | `false` | `true`, `false` | Allow conda to be downgraded. |
| `debug` | bool | `false` | `true`, `false` | Debug mode, normally enabled by `--debug` or `-vvv`. |
| `trace` | bool | `false` | `true`, `false` | Trace-level output, normally enabled by `--trace`. |
| `dev` | bool | `false` | `true`, `false` | Developer mode. The source marks it for removal after its deprecation period ends. |
| `default_python` | string | the running Python's `major.minor` | empty, or a version such as `3.13` | Python version assumed when none is requested. A validator rejects values that are not in that form. |
| `enable_private_envs` | bool | `false` | `true`, `false` | Legacy switch for installing packages into private environments. |
| `error_upload_url` | string | `https://conda.io/conda-post/unexpected-error` | URL | Where error reports were posted. The source marks it for removal after its deprecation period ends. |
| `force_32bit` | bool | `false` | `true`, `false` | Treat a 64-bit platform as 32-bit. |
| `root_prefix` (alias `root_dir`) | string | empty; falls back to conda's own prefix | directory path | Location of the base environment. |
| `sat_solver` | enum | `pycosat` | `pycosat`, `pycryptosat`, `pysat` | Which SAT backend the classic solver uses. |
| `solver_ignore_timestamps` | bool | `false` | `true`, `false` | Ignore package timestamps when the solver picks between otherwise equal builds. |
| `subdir` | string | empty; falls back to the native platform, such as `linux-64` | a platform subdir | Target platform for package selection. |
| `subdirs` | list | the platform subdir plus `noarch` | platform subdirs | Subdirectories searched in each channel. |
| `target_prefix_override` | string | empty | directory path | Overrides prefix rewriting, for example when building container images or RPMs. |
| `register_envs` | bool | `true` | `true`, `false` | Add newly created prefixes to `~/.conda/environments.txt`. |
| `protect_frozen_envs` | bool | `true` | `true`, `false` | Refuse to modify environments marked frozen (a `conda-meta/frozen` file). |
<!-- prettier-ignore-end -->

## Sources

- [Release 26.10.0, conda/conda on GitHub](https://github.com/conda/conda/releases/tag/26.10.0): published 6 November
  2026; source of the 26.10.0 changes listed under Read this first.

Primary source: `conda/base/context.py` and `conda/base/constants.py` at the conda/conda `26.10.0` tag (commit
`e598985`). Where the documentation and the code differ, this page follows the code. To confirm a value on your own
machine, run `conda config --describe` or `conda config --show` on a 26.10.0 install.
