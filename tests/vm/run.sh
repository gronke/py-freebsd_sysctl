#!/usr/bin/env bash
# Boot a FreeBSD VM in QEMU and run the test suite inside it.
# Works on any Linux host with qemu-system-x86, qemu-utils, ovmf and genisoimage installed.
# KVM is used when /dev/kvm is available and falls back to TCG emulation otherwise.
set -euo pipefail

RELEASE=""
SSH_PORT=2222
PYTEST_ARGS=""
WORKDIR=""
KEEP=0
PROVISION_ONLY=0

usage() {
    echo "usage: $0 --release <14.4|15.1> [--ssh-port PORT] [--pytest-args ARGS] [--workdir DIR] [--keep]" >&2
    exit 2
}

while [ $# -gt 0 ]; do
    case "$1" in
        --release) RELEASE="$2"; shift 2 ;;
        --ssh-port) SSH_PORT="$2"; shift 2 ;;
        --pytest-args) PYTEST_ARGS="$2"; shift 2 ;;
        --workdir) WORKDIR="$2"; shift 2 ;;
        --keep) KEEP=1; shift ;;
        --provision-only) PROVISION_ONLY=1; shift ;;
        *) usage ;;
    esac
done
[ -n "${RELEASE}" ] || usage

# Pinned images. Update the checksums from CHECKSUM.SHA256 in the same
# directory when bumping to a new release.
case "${RELEASE}" in
    14.4) IMAGE_SHA256="d957fe56fb596280428328e78e9e4feae00dd361701caa79a061f9bd289eff67" ;;
    15.1) IMAGE_SHA256="e4ca4db889f8559c9b9dfcacc70405c038476f4b6d41649b152d3809a2ed9e1f" ;;
    *) echo "unsupported release: ${RELEASE}" >&2; exit 2 ;;
esac
IMAGE_NAME="FreeBSD-${RELEASE}-RELEASE-amd64-BASIC-CLOUDINIT-ufs.qcow2"
IMAGE_URL="https://download.freebsd.org/releases/VM-IMAGES/${RELEASE}-RELEASE/amd64/Latest/${IMAGE_NAME}.xz"

REPO_ROOT="$(git rev-parse --show-toplevel)"
CACHE_DIR="${XDG_CACHE_HOME:-${HOME}/.cache}/freebsd_sysctl-vm"
mkdir -p "${CACHE_DIR}"

if [ -z "${WORKDIR}" ]; then
    WORKDIR="$(mktemp -d -t freebsd_sysctl-vm-XXXXXX)"
else
    mkdir -p "${WORKDIR}"
fi

QEMU_PIDFILE="${WORKDIR}/qemu.pid"

cleanup() {
    status=$?
    if [ -f "${QEMU_PIDFILE}" ] && kill -0 "$(cat "${QEMU_PIDFILE}")" 2>/dev/null; then
        kill "$(cat "${QEMU_PIDFILE}")" 2>/dev/null || true
    fi
    if [ ${status} -ne 0 ] && [ -f "${WORKDIR}/console.log" ]; then
        echo "=== last lines of VM console ===" >&2
        tail -25 "${WORKDIR}/console.log" >&2 || true
    fi
    if [ ${KEEP} -eq 0 ] && [ ${status} -eq 0 ]; then
        rm -rf "${WORKDIR}"
    else
        echo "workdir kept at ${WORKDIR}" >&2
    fi
    exit ${status}
}
trap cleanup EXIT INT TERM

log() {
    echo "[$(date +%H:%M:%S)] $*" >&2
}

# --- image download and verification -----------------------------------------
if [ ! -f "${CACHE_DIR}/${IMAGE_NAME}" ]; then
    if [ ! -f "${CACHE_DIR}/${IMAGE_NAME}.xz" ]; then
        log "downloading ${IMAGE_NAME}.xz"
        curl -SsL --retry 3 -o "${CACHE_DIR}/${IMAGE_NAME}.xz.part" "${IMAGE_URL}"
        mv "${CACHE_DIR}/${IMAGE_NAME}.xz.part" "${CACHE_DIR}/${IMAGE_NAME}.xz"
    fi
    echo "${IMAGE_SHA256}  ${CACHE_DIR}/${IMAGE_NAME}.xz" | sha256sum -c - >&2
    log "extracting ${IMAGE_NAME}"
    unxz -k "${CACHE_DIR}/${IMAGE_NAME}.xz"
fi

# --- per-run disk, ssh key and cloud-init seed --------------------------------
qemu-img create -q -f qcow2 -b "${CACHE_DIR}/${IMAGE_NAME}" -F qcow2 "${WORKDIR}/disk.qcow2"
qemu-img resize -q "${WORKDIR}/disk.qcow2" +4G

ssh-keygen -q -t ed25519 -N "" -f "${WORKDIR}/id"

SEED_DIR="${WORKDIR}/seed"
mkdir -p "${SEED_DIR}"
cat > "${SEED_DIR}/meta-data" <<EOF
instance-id: freebsd-sysctl-test
local-hostname: freebsd-sysctl-test
EOF
cat > "${SEED_DIR}/user-data" <<EOF
#!/bin/sh
mkdir -p /root/.ssh
chmod 700 /root/.ssh
echo '$(cat "${WORKDIR}/id.pub")' > /root/.ssh/authorized_keys
chmod 600 /root/.ssh/authorized_keys
echo 'PermitRootLogin prohibit-password' >> /etc/ssh/sshd_config
sysrc sshd_enable=YES
sysrc firstboot_freebsd_update_enable=NO
service sshd restart || service sshd start
EOF
genisoimage -quiet -output "${WORKDIR}/seed.iso" -volid cidata -joliet -rock \
    "${SEED_DIR}/user-data" "${SEED_DIR}/meta-data"

# --- firmware -----------------------------------------------------------------
OVMF_CODE=""
for candidate in /usr/share/OVMF/OVMF_CODE_4M.fd /usr/share/OVMF/OVMF_CODE.fd; do
    [ -f "${candidate}" ] && OVMF_CODE="${candidate}" && break
done
[ -n "${OVMF_CODE}" ] || { echo "no OVMF firmware found" >&2; exit 1; }
cp "${OVMF_CODE%CODE*}VARS${OVMF_CODE##*CODE}" "${WORKDIR}/OVMF_VARS.fd"

# --- boot ----------------------------------------------------------------------
ACCEL="tcg"
[ -w /dev/kvm ] && ACCEL="kvm"
log "booting FreeBSD ${RELEASE} (accel=${ACCEL}, ssh port ${SSH_PORT})"
qemu-system-x86_64 \
    -machine q35,accel=${ACCEL} \
    -cpu max \
    -smp 2 \
    -m 4096 \
    -drive if=pflash,format=raw,readonly=on,file="${OVMF_CODE}" \
    -drive if=pflash,format=raw,file="${WORKDIR}/OVMF_VARS.fd" \
    -drive if=virtio,format=qcow2,file="${WORKDIR}/disk.qcow2" \
    -drive file="${WORKDIR}/seed.iso",media=cdrom \
    -netdev user,id=n0,hostfwd=tcp:127.0.0.1:${SSH_PORT}-:22 \
    -device virtio-net-pci,netdev=n0 \
    -display none \
    -vga none \
    -serial "file:${WORKDIR}/console.log" \
    -daemonize \
    -pidfile "${QEMU_PIDFILE}"

SSH_OPTS=(-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null
          -o ConnectTimeout=5 -o IdentitiesOnly=yes -o LogLevel=ERROR
          -i "${WORKDIR}/id" -p "${SSH_PORT}")
run_ssh() {
    ssh "${SSH_OPTS[@]}" root@127.0.0.1 "$@"
}

# Retry wrapper for idempotent commands: the VM reboots at the end of the
# firstboot sequence, and pkg needs the network and remote repositories.
run_ssh_retry() {
    for attempt in 1 2 3 4 5; do
        if run_ssh "$@"; then
            return 0
        fi
        log "ssh command failed, retrying (${attempt}/5)"
        sleep 15
    done
    return 1
}

SSH_TIMEOUT="${SSH_TIMEOUT:-1800}"
log "waiting for ssh (timeout ${SSH_TIMEOUT}s)"
deadline=$(( $(date +%s) + SSH_TIMEOUT ))
# the firstboot sentinel is gone once growfs and firstboot scripts finished,
# so this does not race against the reboot at the end of the first boot
until run_ssh "test ! -e /firstboot" 2>/dev/null; do
    if [ "$(date +%s)" -ge "${deadline}" ]; then
        echo "timed out waiting for ssh" >&2
        exit 1
    fi
    sleep 10
done
log "ssh is up"

# --- provision ------------------------------------------------------------------
log "installing python and pytest"
run_ssh_retry "env ASSUME_ALWAYS_YES=yes pkg bootstrap -f >/dev/null && pkg install -qy python3" >&2
PY_SUFFIX=$(run_ssh "python3 -c 'import sys; print(f\"py{sys.version_info[0]}{sys.version_info[1]}\")'")
run_ssh_retry "pkg install -qy ${PY_SUFFIX}-pytest ${PY_SUFFIX}-pytest-benchmark" >&2

if [ ${PROVISION_ONLY} -eq 1 ]; then
    log "VM provisioned; connect with: ssh ${SSH_OPTS[*]} root@127.0.0.1"
    trap - EXIT INT TERM
    exit 0
fi

# --- ship the working tree and run the tests -------------------------------------
log "copying source tree"
(cd "${REPO_ROOT}" && git ls-files -z | tar -czf - --null -T -) \
    | run_ssh "rm -rf /root/src && mkdir -p /root/src && tar -xzf - -C /root/src"

log "running pytest"
set +e
run_ssh "cd /root/src && python3 -m pytest tests -v --benchmark-disable ${PYTEST_ARGS}"
result=$?
set -e
log "pytest exited with ${result}"
exit ${result}
