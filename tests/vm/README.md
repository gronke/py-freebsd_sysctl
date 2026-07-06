# FreeBSD VM test harness

`run.sh` boots an official FreeBSD VM image in QEMU and runs the test suite inside it.
The same script drives local test runs on a Linux machine and the GitHub Actions workflow.

## Host requirements

Linux with `qemu-system-x86`, `qemu-utils`, `ovmf`, `genisoimage`, `curl`, `xz-utils` and an ssh client.
KVM is used when `/dev/kvm` is accessible; without it QEMU falls back to TCG emulation, which works but is roughly an order of magnitude slower.

## Usage

```
tests/vm/run.sh --release 14.4
tests/vm/run.sh --release 15.1 --ssh-port 2223 --pytest-args '-k test_sysctl_types'
```

Options:

| Option | Description |
| --- | --- |
| `--release` | FreeBSD release to test against (`14.4` or `15.1`). |
| `--ssh-port` | Host port forwarded to the VM's sshd (default 2222); pick distinct ports for parallel runs. |
| `--pytest-args` | Extra arguments appended to the pytest invocation. |
| `--workdir` | Working directory for disk overlay, seed ISO, keys and console log (default: a fresh temp dir). |
| `--keep` | Keep the working directory after a successful run. |
| `--provision-only` | Stop after provisioning and leave the VM running for interactive ssh. |

The environment variable `SSH_TIMEOUT` bounds the wait for sshd in seconds (default 1800).
On failure the working directory is kept and the tail of the VM console log is printed.

## How it works

1. Downloads `FreeBSD-<release>-RELEASE-amd64-BASIC-CLOUDINIT-ufs.qcow2.xz` from download.freebsd.org into `~/.cache/freebsd_sysctl-vm/` and verifies it against a checksum pinned in the script.
2. Creates a qcow2 overlay, an ephemeral ssh key and a NoCloud cloud-init seed ISO that authorizes the key for root and enables sshd.
3. Boots the image headless under UEFI (OVMF) with virtio disk and network and a forwarded ssh port.
4. Installs Python and pytest from FreeBSD packages, copies the tracked files of the working tree into the VM and runs `pytest`.

## Design notes

Images are downloaded on demand and cached in `~/.cache/freebsd_sysctl-vm/` outside the repository; VM disks and seed images never enter version control.

The 14.x images run freebsd-update on first boot and apply base-system patches before sshd becomes reachable.
This delays the first ssh connection by a few minutes with KVM and considerably longer under TCG; the seed cannot prevent it because nuageinit executes shell user-data only at rc.local time.
Expect 15.x images to become reachable faster.

## Updating to a new FreeBSD release

1. Add the release and its checksum to the `case` block in `run.sh`.
   The checksum comes from `CHECKSUM.SHA256` in `https://download.freebsd.org/releases/VM-IMAGES/<release>-RELEASE/amd64/Latest/`.
2. Update the matrix in `.github/workflows/ci.yml`.
3. Drop releases that reached end of life.
