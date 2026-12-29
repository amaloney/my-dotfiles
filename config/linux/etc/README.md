# NAS mounts + borgmatic backups

When the laptop joins the home network, the NAS shares mount (and recover by themselves from
[network drops](#network-drops)), and a whole-machine backup (`/` and `/efi`) runs in the background to
`$BACKUP_MOUNT/borg/$(hostname)`, at most once every 20 hours. Other Arch machines on the network can mount the same
shares by hand with `nas-mount` ([Other machines](#other-machines)).

## Site config: the only private file

Everything specific to one home network lives in one file, `config/linux/etc/nas-mounts.conf` (git-ignored):

| Setting            | Example                                  | Used for                                                    |
| ------------------ | ---------------------------------------- | ----------------------------------------------------------- |
| `NAS_HOST`         | `nas.local`                              | the NAS's name or IP                                        |
| `HOME_CONNECTIONS` | `("My Home Wi-Fi" "Wired connection 1")` | NetworkManager connections that mean "home"                 |
| `SHARES`           | `"/volume1/media /mnt/media rw,soft,…"`  | export on the NAS, mount point, mount options               |
| `BACKUP_MOUNT`     | `/mnt/backup`                            | the share the borg repository lives on (laptop only)        |
| `PRIVATE_STRINGS`  | `("192.168.1.10")`                       | extra values the pre-commit hook refuses to commit (IPs, …) |

Create it once from the template, then fill it in:

```bash
cp config/linux/etc/nas-mounts.conf.example config/linux/etc/nas-mounts.conf
nmcli --fields NAME,TYPE connection show      # connection names for HOME_CONNECTIONS
showmount -e nas.local                        # export paths for SHARES (use your NAS's name)
```

`install.sh` copies it to `/etc/nas-mounts.conf`. The scripts read it from there, and only if root owns it and nobody
else can write to it. Templates (`borgmatic-nas.service`, `borgmatic/config.yaml`) get `BACKUP_MOUNT` and the hostname
filled in at install time, so the tracked files hold no site values.

**Commands in this README** use `$NAS_HOST` and `$BACKUP_MOUNT`. Load them into your shell first:

```bash
source /etc/nas-mounts.conf
```

The private files are `config/linux/etc/nas-mounts.conf` and `config/linux/etc/fstab` (this machine's disk UUIDs;
template `config/linux/etc/fstab.example`). See [Publishing safely](#publishing-safely) for how they are kept out of
git.

## Files

| Repo file                                                     | Installed to (root-owned copy) | Role                                                                         |
| ------------------------------------------------------------- | ------------------------------ | ---------------------------------------------------------------------------- |
| `config/linux/etc/nas-mounts.conf` (private)                  | `/etc/nas-mounts.conf`         | Site values: NAS host, home connections, shares, backup share                |
| `config/linux/etc/NetworkManager/dispatcher.d/50-nas-mounts`  | same, from `etc/` or `usr/` on | Mount shares on home connections; stop backup + unmount on `pre-down`        |
| `config/linux/etc/systemd/system/nas-mounts-watch.service`    | same, from `etc/` or `usr/` on | Runs the script with `--watch`: recover from [network drops](#network-drops) |
| `config/linux/etc/borgmatic/config.yaml` (template)           | `/etc/borgmatic/config.yaml`   | What to back up, retention, checks, notification hooks                       |
| `config/linux/etc/systemd/system/borgmatic-nas.service` (tpl) | same, from `etc/` or `usr/` on | Runs when the `BACKUP_MOUNT` share mounts                                    |
| `config/linux/etc/systemd/system/borgmatic-nas.timer`         | same, from `etc/` or `usr/` on | Daily attempt for days spent connected without a reconnect                   |
| `config/linux/usr/local/lib/borgmatic-nas/due.sh`             | same, from `etc/` or `usr/` on | Skip if the last success is under 20 h old                                   |
| `config/linux/usr/local/lib/borgmatic-nas/run.sh`             | same, from `etc/` or `usr/` on | Run borgmatic; progress → `/run/borgmatic-nas/status.json`                   |
| `config/linux/usr/local/lib/borgmatic-nas/notify.sh`          | same, from `etc/` or `usr/` on | Desktop notifications to the logged-in user                                  |
| `config/linux/usr/local/bin/nas-mount`                        | same, from `etc/` or `usr/` on | Mount or unmount the shares by hand: `nas-mount [--unmount] [SHARE...]`      |
| `.githooks/pre-commit`                                        | (enabled by `install.sh`)      | Blocks commits that add private values or private files                      |

Files are copied, never symlinked: root must not run scripts from a user-writable repo.

## Update after editing

After the first-time install below, re-run this whenever you edit any file in the table above:

```bash
sudo bash install.sh --system --skip-tools
```

It copies changed files as root-owned copies, fixes the `pre-down.d` link, reloads systemd and enables the units.

## First-time install (Arch Linux)

Do the steps in order, top to bottom. Each step says what you should see. If you see something else, the step tells you
what it means.

Before step 1, create the [site config](#site-config-the-only-private-file).

Two rules for the whole setup:

- **Never replace the passphrase once the repository exists.** A new passphrase cannot open a repository made with the
  old one.
- **The passphrase file holds only the passphrase.** The exported key (step 7) goes in your password manager, never in
  `/etc/borgmatic/passphrase`. Writing the key there makes every backup fail with `Passphrase … is incorrect`.

### Where am I?

If the setup was interrupted, run these to find the first step that is not done yet, and continue from there.
`sudo stat` printing `No such file or directory` is normal before step 5: it means the passphrase has not been created
yet.

| Command                                                   | Done                       | Not done yet                                   | Go to                                   |
| --------------------------------------------------------- | -------------------------- | ---------------------------------------------- | --------------------------------------- |
| `findmnt "$BACKUP_MOUNT"`                                 | one `nfs4` line            | no output                                      | step 2                                  |
| `pacman -Q borg borgmatic jq nfs-utils libnotify`         | five packages listed       | `was not found`                                | step 3                                  |
| `systemctl is-enabled borgmatic-nas.timer`                | `enabled`                  | `disabled` or `not-found`                      | step 4                                  |
| `sudo stat --format='%a %U %s' /etc/borgmatic/passphrase` | `600 root 45`              | `No such file or directory`                    | step 5                                  |
|                                                           |                            | `600 root` with any size other than 45         | [Reset](#reset-start-from-zero), step 5 |
| `sudo borgmatic repo-list`                                | no error                   | `does not exist` / `is not a valid repository` | step 6                                  |
| `sudo borgmatic repo-list`                                | lists at least one archive | no archives listed                             | step 7, then step 8                     |

### 1. Let root write to the NAS share

In DSM, go to Control Panel → Shared Folder → the backup share (`BACKUP_MOUNT`) → Edit → NFS Permissions. Edit the rule
for this machine (or the home subnet, e.g. `192.168.0.0/24`):

- **Privilege:** Read/Write
- **Squash:** _Map root to admin_

The backup runs as root. With the default squash, the NAS turns root into a user that cannot write the repository. Step
2 tests this.

### 2. Mount the share and test that root can write

The laptop mounts the shares through systemd, so each share needs a line in `/etc/fstab`. Generate them from the site
config (once; check `/etc/fstab` does not have them already):

```bash
bash config/linux/usr/local/bin/nas-mount --fstab --config config/linux/etc/nas-mounts.conf | sudo tee -a /etc/fstab
sudo systemctl daemon-reload
```

Then, on the home network:

```bash
source config/linux/etc/nas-mounts.conf
findmnt "$BACKUP_MOUNT" || sudo systemctl start "$(systemd-escape --path --suffix=mount "$BACKUP_MOUNT")"
sudo touch "$BACKUP_MOUNT/.write-test" && sudo rm "$BACKUP_MOUNT/.write-test"
```

The first line mounts the share only if it is not mounted already. The second line creates and deletes a test file as
root.

**You should see:** a `findmnt` line ending in `nfs4 …` (or nothing, if the mount was just started), and no output from
the second line.

**If you see** `Permission denied`: step 1 is not in effect. Check the squash setting, then unmount
(`sudo umount "$BACKUP_MOUNT"`) and run this step again.

### 3. Install the packages

```bash
sudo pacman -S --needed borg borgmatic jq nfs-utils libnotify
```

**You should see:** `pacman -Q borg borgmatic jq nfs-utils libnotify` lists all five.

### 4. Install the system files

From the root of this repository:

```bash
sudo bash install.sh --system --skip-tools
```

**You should see:** an `OK` or `SKIP` line for each file in the table at the top, `units enabled`, and then
`MANUAL: finish the one-time setup in config/linux/etc/README.md`. That last line is expected at this point: the backup
timer starts in step 8, once the passphrase and repository exist. Until then the backup service skips itself instead of
failing.

### 5. Create the passphrase

```bash
sudo install -d -m 700 -o root -g root /etc/borgmatic
sudo sh -c 'umask 077; set -o noclobber; openssl rand -base64 32 > /etc/borgmatic/passphrase'
sudo stat --format='%a %U %s' /etc/borgmatic/passphrase
sudo cat /etc/borgmatic/passphrase
```

**You should see:** `600 root 45` from `stat`, then a 44-character passphrase. **Copy the passphrase into your password
manager now.**

**If you see** `cannot overwrite existing file`: a passphrase already exists. Do not delete it. Run the `stat` line: if
it prints `600 root 45`, continue at step 6. Any other size means the file holds something else (often the exported key,
about 800 bytes): go to [Reset](#reset-start-from-zero).

`config/linux/etc/.gitignore` and the pre-commit hook guard `config/linux/etc/borgmatic/passphrase`, so the file cannot
be committed to this repo by accident.

### 6. Create the repository

The share must still be mounted (step 2).

```bash
sudo borgmatic repo-create --encryption repokey-blake2 --make-parent-dirs
sudo borgmatic repo-list
```

borgmatic reads the passphrase from step 5, and skips creation if the repository already exists.

**You should see:** no errors, and `repo-list` printing nothing (there are no archives yet).

Do not run `sudo borg init` by hand: it asks you to type a passphrase, which then does not match the file from step 5.

### 7. Save the key in your password manager

Restoring needs both the key and the passphrase. The key is stored inside the repository on the NAS, so keep a copy
somewhere else:

```bash
sudo borgmatic key export
```

**You should see:** a block starting with `BORG_KEY`, about 800 characters. **Paste it into your password manager
only.** Do not write it to `/etc/borgmatic/passphrase` or to a file in your home directory. If you are not sure you
saved it, run the command again: it prints the same key every time.

### 8. Run the first full backup and start the timer

Use a wired connection: the first run copies everything, and later runs only send changes.

```bash
sudo borgmatic config validate
sudo borgmatic create --progress --verbosity 1
sudo install -d /var/lib/borgmatic-nas && sudo touch /var/lib/borgmatic-nas/last-success
sudo systemctl start borgmatic-nas.timer
```

The `touch` line records the backup, so the service does not run a second full backup straight away.

**You should see:** `config validate` ends with `All configuration files are valid`, and `create` ends without an error.

**If the backup is interrupted** (Ctrl-C, sleep, network loss): run the same `create` command again. Borg saves a
checkpoint every 30 minutes, so at most that much is sent again. If it then reports `Failed to create/acquire the lock`,
make sure no backup is running (`systemctl is-active borgmatic-nas` prints `inactive` or `failed`), then run
`sudo borgmatic break-lock`.

### 9. Check that it worked

```bash
sudo borgmatic repo-list
systemctl list-timers borgmatic-nas.timer
```

**You should see:** one archive named `<hostname>-<date>`, and the timer with a time in the `NEXT` column.

Then test a restore of one `/etc` file and one `$HOME` file (see [Restore](#restore)). Setup is complete: from now on a
backup runs when the laptop joins the home network, at most once every 20 hours.

### What the errors mean

| Message                                                          | Cause                                                                       | Fix                                                                      |
| ---------------------------------------------------------------- | --------------------------------------------------------------------------- | ------------------------------------------------------------------------ |
| `stat: cannot statx '/etc/borgmatic/passphrase': No such file`   | Step 5 is not done yet                                                      | Do step 5                                                                |
| `cat: /etc/borgmatic/passphrase: No such file or directory`      | Step 5 is not done yet                                                      | Do step 5                                                                |
| `Error getting local Borg version`                               | borgmatic could not read the passphrase; the real error is above it         | Read the line above it                                                   |
| `A repository already exists at …`                               | `borg init` was run on an existing repository                               | Run `sudo borgmatic repo-list`; if it works, continue at step 7          |
| `Passphrase supplied in BORG_PASSCOMMAND … is incorrect`         | The passphrase file does not match the repository (often: it holds the key) | Put the right passphrase in the file, or [reset](#reset-start-from-zero) |
| `Repository … does not exist` / `… is not a valid repository`    | Share not mounted, or step 6 is not done                                    | Mount the share (step 2), then do step 6                                 |
| `Permission denied` writing under `$BACKUP_MOUNT`                | NFS squash maps root to a user who cannot write                             | Do step 1                                                                |
| `systemctl status borgmatic-nas` shows `Condition … was not met` | Share not mounted, or the passphrase does not exist yet                     | Nothing, if setup is not finished; otherwise mount the share             |
| `Failed to create/acquire the lock … (timeout)` / exit status 73 | A killed run (reboot, crash) left a lock; borg sees it as another host's    | Make sure no backup is running, then `sudo borgmatic break-lock`         |

## Reset (start from zero)

Use this when the passphrase is lost or wrong, or the setup is in a state you cannot explain. **It deletes every backup
of this machine on the NAS.** The share must be mounted so the repository can be removed.

```bash
# 1. stop anything that could be writing
sudo systemctl stop borgmatic-nas.timer borgmatic-nas.service

# 2. delete the repository (all archives) and the passphrase
source /etc/nas-mounts.conf
nas-mount "$BACKUP_MOUNT"
sudo rm -r "$BACKUP_MOUNT/borg/$(hostname)"
sudo rm -f /etc/borgmatic/passphrase

# 3. delete local state: last-run stamps, status file, borg's cache of the old repository, borgmatic's check schedule
sudo rm -rf /var/lib/borgmatic-nas /run/borgmatic-nas/status.json
sudo rm -rf /root/.cache/borg /root/.local/state/borgmatic

# 4. delete old key exports left in your home directory, and clear the failed state
sudo rm -f ~/borg-key-*.txt
sudo systemctl reset-failed borgmatic-nas.service
```

Also delete the old passphrase and key from your password manager: they open nothing now. Then continue at
[step 5](#5-create-the-passphrase) of the first-time install. Steps 1 to 4 survive a reset; the timer is started again
in step 8. To remove the installed files as well, follow [Uninstall](#uninstall) and start again at step 3.

## Day to day

| Task                   | Command                                                                             |
| ---------------------- | ----------------------------------------------------------------------------------- |
| Is a backup running?   | `systemctl status borgmatic-nas` · `cat /run/borgmatic-nas/status.json`             |
| Logs                   | `journalctl -u borgmatic-nas -b`                                                    |
| Force a backup now     | `sudo rm /var/lib/borgmatic-nas/last-success && sudo systemctl start borgmatic-nas` |
| List archives          | `sudo borgmatic list`                                                               |
| Mount shares by hand   | `nas-mount` (all) · `nas-mount photos tv` · `nas-mount --unmount` · `--dry-run`     |
| Mount-related failures | `journalctl -t nas-mounts -b`                                                       |
| Shares stuck or gone   | [If the shares do not come back](#if-the-shares-do-not-come-back)                   |

`status.json` holds `state` (`running` / `finished` / `failed`), `bytes`, `files`, the current `path`, and an estimated
`percent`. The estimate is based on the previous archive's size, so it is `null` on the first run. A top-bar indicator
can read this file.

## Network drops

The shares recover by themselves from any network drop. Two parts work together:

- **The dispatcher** (`50-nas-mounts`) reacts at once when NetworkManager brings a home connection up or down.
- **The watcher** (`nas-mounts-watch.service`) runs the same script with `--watch`. Every 20 seconds it fixes anything
  the dispatcher missed. It probes the NAS's NFS port (2049), not ping, because the NAS can answer ping while NFS is
  down.

| What happened                              | What the shares do                                                                                                                                                           |
| ------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Laptop leaves the home network             | Dispatcher stops the backup (borg writes a checkpoint) and unmounts on `pre-down`/`down`. If that event is missed, the watcher unmounts within 20 s. Remount on return home. |
| NAS goes offline, laptop stays connected   | After 3 failed probes in a row (about 1 minute), the watcher stops the backup and unmounts. When the NAS answers again, it remounts everything.                              |
| Internet drops, home network stays up      | Nothing to do: the NAS is on the LAN and its name resolves over mDNS, which does not need the internet.                                                                      |
| Router reboots, NAS gets a new IP          | The watcher sees shares still bound to the old IP and remounts them at the new one.                                                                                          |
| A share fails to mount (NAS still booting) | The watcher retries every 20 s while the NAS is reachable.                                                                                                                   |

Why unmount at all: the backup share is a `hard` mount. With the NAS gone, anything that touches it waits forever
without an error (`ls`, the file manager, a shell tab-completing a path, a running backup), and Ctrl-C does not stop it.
`soft` shares fail within a minute with `Input/output error`, or with `Stale file handle` once the NAS is back. The
script never stats a share to check it (it reads the kernel mount table), so it cannot hang on one.

The watcher keeps every share mounted while you are home. To keep one unmounted on purpose, stop the watcher first:
`sudo systemctl stop nas-mounts-watch`. It starts again at the next boot.

Watch it work: `journalctl -t nas-mounts -f`.

### If the shares do not come back

Use these steps when the NAS has been offline for a while and the shares are still missing or stuck after it is back.
The watcher normally does steps 2 and 4 for you; doing them by hand is harmless. First check that the watcher is
running: `systemctl is-active nas-mounts-watch` should print `active`. If it does not, run
`sudo systemctl start nas-mounts-watch` and wait a minute.

Do the steps in order.

#### 1. Check that the NAS is really down

```bash
source /etc/nas-mounts.conf
getent hosts "$NAS_HOST"
ping -c 3 "$NAS_HOST"
```

**You should see:** if the NAS is down, `getent` prints nothing, or `ping` reports `100% packet loss`.

**If you see** replies from `ping`: the NAS is still on the network. If a share still fails, the NAS is up but NFS is
not serving it. Go to step 3 and check NFS on the NAS.

#### 2. Unmount the shares and stop the backup

Do this while the NAS is still down. It releases programs that are stuck on the shares:

```bash
sudo systemctl stop borgmatic-nas.timer borgmatic-nas.service
nas-mount --unmount
```

`systemctl stop` can take up to 2 minutes when a backup is stuck on the share. It then kills the backup. `nas-mount`
tries a clean unmount first and forces it when the NAS does not answer.

**You should see:** `(no NFS shares mounted)` at the end. Stuck programs (file manager windows, terminals) start
responding again, or exit with an I/O error.

**If you see** a program that is still stuck after the unmount: close its window or `kill -9` it. A program stuck on a
hard mount can only be stopped once the mount is gone.

#### 3. Bring the NAS back

- Check that the NAS is powered on and its network lights are on. Check the cable and the switch port. Restart the
  switch or router if other devices are offline too.
- Wait for DSM to open at `http://<NAS_HOST>:5000`. A NAS that shut down uncleanly can take several minutes to check its
  volumes.
- In DSM → Storage Manager, check that every volume shows **Healthy**. A share on a crashed or read-only volume does not
  mount, or mounts read-only.
- In DSM → Control Panel → File Services → NFS, check that NFS is still enabled.

Then check from the laptop that the NAS is serving the shares:

```bash
showmount -e "$NAS_HOST"
```

**You should see:** every export path from `SHARES` in `/etc/nas-mounts.conf` listed.

**If you see** `RPC: Program not registered` or `Connection refused`, NFS is not running on the NAS. If a share is
missing from the list, its volume is not mounted on the NAS. Fix these in DSM before you continue.

#### 4. Remount the shares

```bash
nas-mount
```

Before `install.sh` has installed it, run
`sudo bash config/linux/usr/local/bin/nas-mount --config config/linux/etc/nas-mounts.conf` from this repository. It
checks that the NAS answers, clears mounts that failed earlier, mounts every share, and prints why any share did not
mount. Shares with an `/etc/fstab` line mount through systemd, like the dispatcher does, so mounting the backup share
also starts the backup service again: if a backup is due, it runs in the background.

Another way to remount everything is to reconnect to the network (GNOME network menu, or
`nmcli connection up "<connection name>"`). This runs the dispatcher, which unmounts and then mounts every share.

**You should see:** a `✔` line and one `nfs4` line in the final table for each share, and `ls` on any share listing
files.

**If you see** `Stale file handle` on a share: steps 2 and 4 were not done for that share. Run both again.

#### 5. Start the timer again and check the backup

```bash
sudo systemctl start borgmatic-nas.timer
sudo borgmatic repo-list
```

**You should see:** the timer running again, and `repo-list` listing your archives without an error. A backup that the
outage interrupted may leave a `.checkpoint` archive. The next backup resumes from it, and pruning removes it later.

**If you see** `Failed to create/acquire the lock` (exit status 73): make sure no backup is running
(`systemctl is-active borgmatic-nas` prints `inactive` or `failed`), then run `sudo borgmatic break-lock`. To run the
missed backup now instead of waiting for the next one, use _Force a backup now_ from [Day to day](#day-to-day).

## Restore

```bash
sudo mkdir -p /mnt/borg-restore
sudo borgmatic mount --archive latest --mount-point /mnt/borg-restore
# browse / copy files out, then:
sudo borgmatic umount --mount-point /mnt/borg-restore
```

Test a restore of one `/etc` file and one `$HOME` file after the first backup.

## Other machines

Any Arch Linux machine on the home network can mount the shares by hand. It needs two files from the laptop:
`config/linux/usr/local/bin/nas-mount` and the private `config/linux/etc/nas-mounts.conf` (neither is in git for other
machines to clone; the config must not be). Copy both over:

```bash
scp config/linux/usr/local/bin/nas-mount config/linux/etc/nas-mounts.conf othermachine:
ssh -t othermachine 'sudo bash ~/nas-mount --install --config ~/nas-mounts.conf && rm ~/nas-mounts.conf && nas-mount'
```

`--install` puts the script in `/usr/local/bin` and the config in `/etc/nas-mounts.conf` (root-owned). From then on:
`nas-mount`, `nas-mount photos`, `nas-mount --unmount`. The other machine needs no `/etc/fstab` lines: shares without
one are mounted directly, with the options from `SHARES`.

When something is missing, `nas-mount` says what to do:

| It says                                  | Fix                                                                                    |
| ---------------------------------------- | -------------------------------------------------------------------------------------- |
| `the NFS client is not installed`        | `sudo pacman -S --needed nfs-utils`                                                    |
| `cannot find <nas>.local on the network` | Set up mDNS (`avahi`, `nss-mdns`; it prints the steps), or `nas-mount --host <NAS IP>` |
| `The NAS refused this machine`           | In DSM, add an NFS permission rule for that machine's IP (it prints it) or the subnet  |
| `does not answer on the NFS port`        | NAS off, or NFS disabled in DSM                                                        |

These machines do not get the dispatcher or watcher, so after a network drop run `nas-mount` again.

## Publishing safely

The repository can be public: the tracked files hold no site values. Three layers keep it that way:

1. **Private files are git-ignored:** `config/linux/etc/nas-mounts.conf` and `config/linux/etc/fstab`
   (`config/linux/etc/.gitignore`). The borg passphrase is never in the repository at all. Agent plans and chat logs
   (`.harness/`) are ignored too.
2. **Templates instead of values:** the backup unit and borgmatic config hold `@…@` placeholders, filled in by
   `install.sh`. Scripts read `/etc/nas-mounts.conf`.
3. **The pre-commit hook** (`.githooks/pre-commit`, enabled by `bash install.sh`) refuses a commit that stages a private
   file, or that adds `NAS_HOST`, a `HOME_CONNECTIONS` name, a `PRIVATE_STRINGS` value or this machine's hostname
   anywhere. For values that belong in no config (your name, a domain), list them one per line in
   `.git/info/private-strings`, which is never pushed.

Check before the first push: `git config core.hooksPath` prints `.githooks`, and
`git grep -i -F -f <(source config/linux/etc/nas-mounts.conf; printf '%s\n' "$NAS_HOST" "${HOME_CONNECTIONS[@]}" "${PRIVATE_STRINGS[@]}" "$(uname -n)")`
finds nothing.

Not covered by the hook: values in files committed before it was enabled (check with the `git grep` above), and what the
share names say (photos, movies, …). The design itself is public too: someone who reads this README learns that root on
the laptop can delete its backups. Synology snapshots on the backup share close that gap.

## Uninstall

```bash
sudo systemctl disable --now borgmatic-nas.timer borgmatic-nas.service nas-mounts-watch.service
sudo rm /etc/systemd/system/borgmatic-nas.{service,timer} /etc/systemd/system/nas-mounts-watch.service
sudo rm /etc/borgmatic/config.yaml /etc/nas-mounts.conf /usr/local/bin/nas-mount
sudo rm /etc/NetworkManager/dispatcher.d/50-nas-mounts /etc/NetworkManager/dispatcher.d/pre-down.d/50-nas-mounts
sudo rm -r /usr/local/lib/borgmatic-nas
sudo systemctl daemon-reload
```

Keep `/etc/borgmatic/passphrase` and the exported key for as long as you want the existing archives readable.

# KVM lid switch (logind)

| Repo file                                                | Installed to (root-owned copy) | Role                                           |
| -------------------------------------------------------- | ------------------------------ | ---------------------------------------------- |
| `config/linux/etc/systemd/logind.conf.d/50-kvm-lid.conf` | same, from `etc/` or `usr/` on | Closed lid on AC: stay awake. Battery: suspend |

The laptop runs lid-closed behind an HDMI + USB switch. Switching the KVM away drops the monitor's hot-plug signal,
`gsd-power` releases its lid-switch inhibitor, and logind's default `HandleLidSwitch=suspend` puts the machine into
s2idle. A key press after switching back wakes it, but the display stays blank. GNOME has no setting for this; logind
owns lid handling.

Installed by `sudo bash install.sh --system --skip-tools`. Apply without logging out:

```bash
sudo systemctl kill -s HUP systemd-logind
busctl get-property org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager HandleLidSwitchExternalPower
# s "ignore"
```

Uninstall: `sudo rm /etc/systemd/logind.conf.d/50-kvm-lid.conf && sudo systemctl kill -s HUP systemd-logind`.
