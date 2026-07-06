# Copyright (c) 2019, Stefan Grönke
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted providing that the following conditions
# are met:
# 1. Redistributions of source code must retain the above copyright
#    notice, this list of conditions and the following disclaimer.
# 2. Redistributions in binary form must reproduce the above copyright
#    notice, this list of conditions and the following disclaimer in the
#    documentation and/or other materials provided with the distribution.
#
# THIS SOFTWARE IS PROVIDED BY THE AUTHOR ``AS IS'' AND ANY EXPRESS OR
# IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
# WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED.  IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY
# DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
# DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS
# OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION)
# HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT,
# STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING
# IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.
import errno
import os.path
import pytest
import subprocess
import sys

import freebsd_sysctl


@pytest.fixture
def sysctl_types():
    stdout = subprocess.check_output(["/sbin/sysctl", "-a", "-t"])
    lines = stdout.decode().strip().split("\n")
    
    return dict(filter(
        lambda x: not x[0].endswith("."),
        [x.split(": ", maxsplit=1) for x in lines]
    ))


def map_sysctl_type(ctl_type: freebsd_sysctl.types.CtlType) -> str:
    if ctl_type == freebsd_sysctl.types.NODE:
        return "node"
    elif ctl_type == freebsd_sysctl.types.INT:
        return "integer"
    elif ctl_type == freebsd_sysctl.types.STRING:
        return "string"
    elif ctl_type == freebsd_sysctl.types.S64:
        return "int64_t"
    elif ctl_type == freebsd_sysctl.types.OPAQUE:
        return "opaque"
    elif ctl_type == freebsd_sysctl.types.UINT:
        return "unsigned integer"
    elif ctl_type == freebsd_sysctl.types.LONG:
        return "long integer"
    elif ctl_type == freebsd_sysctl.types.ULONG:
        return "unsigned long"
    elif ctl_type == freebsd_sysctl.types.U64:
        return "uint64_t"
    elif ctl_type == freebsd_sysctl.types.U8:
        return "uint8_t"
    elif ctl_type == freebsd_sysctl.types.U16:
        return "uint16_t"
    elif ctl_type == freebsd_sysctl.types.S8:
        return "int8_t"
    elif ctl_type == freebsd_sysctl.types.S16:
        return "int16_t"
    elif ctl_type == freebsd_sysctl.types.S32:
        return "int32_t"
    elif ctl_type == freebsd_sysctl.types.U32:
        return "uint32_t"
    raise Exception(f"Unknown CtlType: {ctl_type}")


def test_sysctl_names(sysctl_types):
    for sysctl_name, sysctl_type in sysctl_types.items():
        current_sysctl = freebsd_sysctl.Sysctl(sysctl_name)
        resolved_sysctl = freebsd_sysctl.Sysctl(oid=current_sysctl.oid)
        assert sysctl_name == resolved_sysctl.name


def test_sysctl_types(sysctl_types):
    for sysctl_name, sysctl_type in sysctl_types.items():
        current_sysctl = freebsd_sysctl.Sysctl(sysctl_name)
        current_mapped_type = map_sysctl_type(current_sysctl.ctl_type)
        assert sysctl_type == current_mapped_type, sysctl_name

OPAQUES = [
    ("kern.clockrate", "S,clockinfo"),
    ("vm.loadavg", "S,loadavg"),
    ("kern.boottime", "S,timeval"),
    ("vm.vmtotal", "S,vmtotal"),
    # ("", "S,input_id"), # doesn't seem to exist
    ("hw.pagesizes.", "S,pagesizes")
    # ("", "S,efi_map_header"), # amd64 only
    # ("machdep.smap", "S,bios_smap_xattr"), # amd64/i386 only
]

@pytest.mark.parametrize("sysctl_name, expected", OPAQUES)
def test_sysctl_opaque_fmt(sysctl_name, expected):
    sysctl = freebsd_sysctl.Sysctl(sysctl_name)
    assert sysctl.fmt == expected


WELL_KNOWNS = [
    # sysctl-type-name, sysctl name, sysctl -t
    ["CTLTYPE_INT", "kern.osrevision", "integer"],
    ["CTLTYPE_STRING", "kern.ostype", "string"],
    ["CTLTYPE_U8", "kern.poweroff_on_panic", "uint8_t"],
    ["CTLTYPE_U64", "kern.epoch.stats.epoch_calls", "uint64_t"],
    ["CTLTYPE_UINT", "kern.maxvnodes", "unsigned integer"],
    ["CTLTYPE_LONG", "vm.kvm_size", "long integer"],
    ["CTLTYPE_ULONG", "vm.kmem_size", "unsigned long"]
]

@pytest.mark.parametrize("item", WELL_KNOWNS)
def test_explicit_list_of_sysctl_value(item):

    sysctl_name = item[1]

    sysctl = freebsd_sysctl.Sysctl(sysctl_name)

    stdout = subprocess.check_output([
        "/sbin/sysctl",
        "-n",
        sysctl_name
    ]).strip().decode()

    assert str(sysctl.value) == stdout

def test_sysctl_values(benchmark, sysctl_types):

    dynamic_sysctl_names = [
        "kern.ipc.pipekva",
        "kern.lastpid",
        "kern.openfiles",
        "kern.cp_time",
        "kern.cp_times",
        "kern.ipc.numopensockets",
        "kern.msgbuf",
        "vm.phys_free",
        "net.inet.tcp.hostcache.list",
        "net.inet.tcp.functions_available",
        # per-process addresses randomized by ASLR
        "kern.ps_strings",
        "kern.usrstack",
        # coupled to the momentary number of TCP connections
        "net.inet.tcp.states",
        "net.inet.tcp.pcbcount",
        "net.inet.tcp.hostcache.count",
        "net.inet.tcp.hostcache.histo",
        "net.inet.tcp.cc.available",
        # reads as an empty string from sysctl(8)
        "kern.boottrace.reset"
    ]

    def lookup_values(sysctl_types):
        for sysctl_name, sysctl_type in sysctl_types.items():
            try:
                yield sysctl_name, freebsd_sysctl.Sysctl(sysctl_name).raw_value
            except OSError:
                # the kernel refuses to read some sysctls, for example
                # NODEs without a handler; sysctl(8) cannot read them either
                continue

    raw_values = dict(benchmark(lookup_values, sysctl_types))

    mismatches = []
    for sysctl_name, sysctl_type in sysctl_types.items():
        if sysctl_name not in raw_values:
            continue
        raw_value = raw_values[sysctl_name]

        if any([
            isinstance(raw_value, freebsd_sysctl.types.OPAQUE),
            isinstance(raw_value, freebsd_sysctl.types.NODE),
            sysctl_name.endswith("counter"),
            sysctl_name.startswith("vm."),
            sysctl_name.startswith("hw."),
            sysctl_name.startswith("vfs."),
            sysctl_name.startswith("kstat."),
            sysctl_name.startswith("dev."),
            sysctl_name.startswith("kern.timecounter."),
            sysctl_name.startswith("kern.tty_"),
            sysctl_name.startswith("kern.epoch.stats."),
            sysctl_name.startswith("debug"),
            (sysctl_name in dynamic_sysctl_names)
        ]):
            continue

        stdout = subprocess.check_output([
            "/sbin/sysctl",
            "-n",
            sysctl_name
        ]).strip().decode()

        current_value = str(raw_value).strip()
        if current_value != stdout:
            mismatches.append(
                f"{sysctl_name}: {current_value!r} != {stdout!r}"
            )

    assert mismatches == []


def test_sysctl_descriptions(benchmark, sysctl_types):

    def lookup_descriptions(sysctl_types):
        for sysctl_name, sysctl_type in sysctl_types.items():
            try:
                yield sysctl_name, freebsd_sysctl.Sysctl(sysctl_name).description
            except OSError as err:
                # dynamic sysctls can vanish between listing and lookup
                if err.errno != errno.ENOENT:
                    raise

    descriptions = dict(benchmark(lookup_descriptions, sysctl_types))

    for sysctl_name, sysctl_type in sysctl_types.items():
        if sysctl_type.upper() == "NODE":
            # skip NODE types because /sbin/sysctl returns multiple results
            continue
        if sysctl_name not in descriptions:
            continue
        stdout = subprocess.check_output([
            "/sbin/sysctl",
            "-d",
            "-n",
            sysctl_name
        ]).decode().strip("\n")

        assert stdout == descriptions[sysctl_name], sysctl_name


def test_security_jail_param_list(benchmark):
    test_node_name = "security.jail.param"
    stdout = subprocess.check_output([
        "/sbin/sysctl",
         "-o",
        test_node_name
    ]).strip().decode()
    child_names = [n.split(": ")[0] for n in stdout.split("\n")]
    assert len(child_names) > 0, "test pre-condition"

    def get_children(test_node_sysctl):
        return list(test_node_sysctl.children)

    test_node_children = benchmark(
        get_children,
        freebsd_sysctl.Sysctl(test_node_name)
    )

    assert len(test_node_children) == len(child_names), (
        "different number of children reported"
    )

    test_node_child_names = [c.name for c in test_node_children]
    assert all([a == b for a, b in zip(test_node_child_names, child_names)]), (
        "the order of children or their names differed"
    )

def test_sysctl_refresh():
    sysctl = freebsd_sysctl.Sysctl("vm.stats.vm.v_free_count")
    last = sysctl.value
    list = []
    for i in range(10):
        list.append(bytearray(10 * 1024 * 1024))
        assert last != sysctl.value
        last = sysctl.value


def test_unknown_sysctl_name_raises():
    with pytest.raises(OSError) as excinfo:
        freebsd_sysctl.Sysctl("kern.does.not.exist").oid
    assert excinfo.value.errno == errno.ENOENT


def test_unknown_sysctl_oid_raises():
    # the kernel echoes unknown OIDs numerically in name lookups,
    # so only the value query reports the missing sysctl
    with pytest.raises(OSError) as excinfo:
        freebsd_sysctl.Sysctl(oid=[0x7fffffff]).value
    assert excinfo.value.errno == errno.ENOENT
BINARY_SYSCTLS = [
    # sysctl name, value changes between reads
    ("kern.boottime", False),
    ("kern.clockrate", False),
    ("vm.loadavg", True)
]

@pytest.mark.parametrize("sysctl_name, volatile", BINARY_SYSCTLS)
def test_opaque_value_returns_complete_bytes(sysctl_name, volatile):
    expected = subprocess.check_output(["/sbin/sysctl", "-b", sysctl_name])
    value = freebsd_sysctl.Sysctl(sysctl_name).value
    assert isinstance(value, bytes)
    assert len(value) == len(expected)
    if not volatile:
        assert value == expected
def test_has_flag():
    assert freebsd_sysctl.flags.SECURE == 0x08000000

    read_only = freebsd_sysctl.Sysctl("kern.ostype")
    assert read_only.has_flag(freebsd_sysctl.flags.RD) is True
    assert read_only.has_flag(freebsd_sysctl.flags.WR) is False

    writable = freebsd_sysctl.Sysctl("kern.hostname")
    assert writable.has_flag(freebsd_sysctl.flags.RW) is True
    assert writable.has_flag(freebsd_sysctl.flags.SECURE) is False
