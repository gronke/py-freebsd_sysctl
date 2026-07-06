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
import ctypes
import errno
import struct
import typing

import freebsd_sysctl.flags
import freebsd_sysctl.libc
import freebsd_sysctl.types
from freebsd_sysctl.__version__ import __version__ as __version__

CTL_MAXNAME = 24
BUFSIZ = 1024  # see /include/stdio.h#L209


class Sysctl:

    _name: str | None
    _oid: list[int] | None
    _kind: int | None
    _fmt: str | None
    _size: int | None
    _description: str | None

    def __init__(
        self,
        name: str | None = None,
        oid: list[int] | None = None
    ) -> None:
        self._name = name
        self._oid = oid
        self._kind = None
        self._fmt = None
        self._size = None
        self._description = None

    @property
    def oid(self) -> list[int]:
        if self._oid is None:
            if self._name is None:
                raise ValueError("Name or OID required")
            self._oid = self.name2oid(self._name)
        return self._oid

    @property
    def name(self) -> str:
        if self._name is None:
            if self._oid is None:
                raise ValueError("Name or OID required")
            self._name = self.oid2name(self._oid)
        return self._name

    @property
    def kind(self) -> int:
        return self.__query_kind_and_fmt()[0]

    @property
    def fmt(self) -> str:
        return self.__query_kind_and_fmt()[1]

    @property
    def size(self) -> int:
        if self._size is None:
            self._size = self.query_size(self.oid, self.ctl_type)
        return self._size

    @property
    def raw_value(self) -> "freebsd_sysctl.types.CtlType":
        return self.query_value(self.oid, self.size, self.ctl_type)

    @property
    def value(self) -> typing.Any:
        value = self.raw_value.value
        if isinstance(value, str):
            return value.strip("\n")
        return value

    @property
    def description(self) -> str:
        if self._description is None:
            self._description = self.query_description(self.oid)
        return self._description.strip("\n")

    @property
    def next(self) -> "Sysctl":
        return self.__class__(oid=self.query_next(self.oid))

    @property
    def children(self) -> typing.Iterator["Sysctl"]:
        if self.ctl_type != freebsd_sysctl.types.NODE:
            return
        try:
            current = self.next
            while self.oid == current.oid[:len(self.oid)]:
                yield current
                current = current.next
        except OSError as err:
            # the last OID of the sysctl tree has no successor
            if err.errno != errno.ENOENT:
                raise

    def __query_kind_and_fmt(self) -> tuple[int, str]:
        if (self._kind is None) or (self._fmt is None):
            self._kind, self._fmt = self.query_fmt(self.oid)
        return (self._kind, self._fmt)

    @staticmethod
    def name2oid(name: str) -> list[int]:
        encoded_name = name.encode()
        res = (ctypes.c_int * CTL_MAXNAME)()
        oldlen = ctypes.c_size_t(ctypes.sizeof(res))

        freebsd_sysctl.libc.sysctl(
            [0, 3],
            res,
            oldlen,
            ctypes.c_char_p(encoded_name),
            len(encoded_name)
        )

        oid_length = int(oldlen.value / ctypes.sizeof(ctypes.c_int))
        return res[:oid_length]

    @staticmethod
    def oid2name(oid: list[int]) -> str:
        buf = ctypes.create_string_buffer(BUFSIZ)
        oldlen = ctypes.c_size_t(ctypes.sizeof(buf))
        freebsd_sysctl.libc.sysctl([0, 1] + oid, buf, oldlen)
        return buf.value.decode()

    @staticmethod
    def query_fmt(oid: list[int]) -> tuple[int, str]:
        buf = ctypes.create_string_buffer(BUFSIZ)
        oldlen = ctypes.c_size_t(ctypes.sizeof(buf))
        freebsd_sysctl.libc.sysctl([0, 4] + oid, buf, oldlen)

        if oldlen.value < 4:
            raise ValueError("response buffer too small")
        result = buf.raw[:oldlen.value]
        kind, = struct.unpack("I", result[:4])
        null_pos = result.find(b"\x00", 4)
        fmt = result[4:null_pos].decode()
        return (kind, fmt)

    @staticmethod
    def query_size(
        oid: list[int],
        ctl_type: "type[freebsd_sysctl.types.CtlType]"
    ) -> int:
        oldlen = ctypes.c_size_t()
        freebsd_sysctl.libc.sysctl(oid, None, oldlen)
        return max(oldlen.value, ctl_type.min_size)

    @staticmethod
    def query_value(
        oid: list[int],
        size: int,
        ctl_type: "type[freebsd_sysctl.types.CtlType]"
    ) -> "freebsd_sysctl.types.CtlType":
        # the value can grow between the size query and the read
        attempts = 4
        while True:
            buf = ctypes.create_string_buffer(size)
            oldlen = ctypes.c_size_t(size)
            try:
                freebsd_sysctl.libc.sysctl(oid, buf, oldlen)
            except OSError as err:
                attempts -= 1
                if (err.errno != errno.ENOMEM) or (attempts == 0):
                    raise
                size *= 2
                continue
            return ctl_type(buf.raw, size)

    @staticmethod
    def query_description(
        oid: list[int]
    ) -> str:
        buf = ctypes.create_string_buffer(BUFSIZ)
        oldlen = ctypes.c_size_t(ctypes.sizeof(buf))
        freebsd_sysctl.libc.sysctl([0, 5] + oid, buf, oldlen)
        return buf.value.decode()

    @staticmethod
    def query_next(oid: list[int]) -> list[int]:
        buf = (ctypes.c_int * CTL_MAXNAME)()
        oldlen = ctypes.c_size_t(ctypes.sizeof(buf))
        freebsd_sysctl.libc.sysctl([0, 2] + oid, buf, oldlen)

        oid_length = int(oldlen.value / ctypes.sizeof(ctypes.c_int))
        return buf[0:oid_length]

    @property
    def ctl_type(self) -> "type[freebsd_sysctl.types.CtlType]":
        return self.get_ctl_type(self.kind, self.fmt)

    @staticmethod
    def get_ctl_type(
        kind: int,
        fmt: str
    ) -> "type[freebsd_sysctl.types.CtlType]":
        return freebsd_sysctl.types.identify_type(kind, fmt)

    def has_flag(self, flag: int) -> bool:
        """Return whether the sysctl has a certain flag."""
        return (self.kind & flag == flag) is True
