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
import typing
import ctypes
import errno
import struct
import enum
import freebsd_sysctl.libc
import freebsd_sysctl.types
import freebsd_sysctl.flags

from freebsd_sysctl.__version__ import __version__

CTL_MAXNAME = 24
BUFSIZ = 1024 # see /include/stdio.h#L209


class Sysctl:

    _name: typing.Optional[str]
    _oid: typing.Optional[typing.List[int]]
    _kind: typing.Optional[int]
    _fmt = typing.Optional[str]
    _size: typing.Optional[int]
    _description: typing.Optional[str]

    def __init__(
        self,
        name: typing.Optional[str]=None,
        oid: typing.Optional[typing.List[int]]=None
    ) -> None:
        self._name = name
        self._oid = oid
        self._kind = None
        self._fmt = None
        self._size = None
        self._description = None

    @property
    def oid(self) -> typing.List[int]:
        if self._oid is None:
            if self.name is None:
                raise ValueError("Name or OID required")
            self._oid = self.name2oid(self.name)
        return self._oid

    @property
    def name(self) -> str:
        if self._name is None:
            if self.oid is None:
                raise ValueError("Name or OID required")
            self._name = self.oid2name(self.oid)
        return self._name

    @property
    def kind(self) -> int:
        if self._kind is None:
            self.__query_kind_and_fmt()
        return self._kind

    @property
    def fmt(self) -> int:
        if self._fmt is None:
            self.__query_kind_and_fmt()
        return self._fmt

    @property
    def size(self) -> int:
        if self._size is None:
            self._size = self.query_size(self.oid, self.ctl_type)
        return self._size

    @property
    def raw_value(self) -> typing.Any:
        return self.query_value(self.oid, self.size, self.ctl_type)

    @property
    def value(self) -> typing.Any:
        v = self.raw_value.value
        if type(v) == str:
            return v.strip("\n")
        return v

    @property
    def description(self) -> str:
        if self._description is None:
            self._description = self.query_description(self.oid)
        return self._description.strip("\n")

    @property
    def next(self):
        return self.__class__(oid=self.query_next(self.oid))

    @property
    def children(self) -> typing.Iterator['Sysctl']:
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

    def __query_kind_and_fmt(self) -> None:
        self._kind, self._fmt = self.query_fmt(self.oid)

    @staticmethod
    def name2oid(name: str) -> typing.List[int]:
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
    def oid2name(oid: typing.List[int]) -> str:
        buf = ctypes.create_string_buffer(BUFSIZ)
        oldlen = ctypes.c_size_t(ctypes.sizeof(buf))
        freebsd_sysctl.libc.sysctl([0, 1] + oid, buf, oldlen)
        return buf.value.decode()

    @staticmethod
    def query_fmt(oid: typing.List[int]) -> typing.Tuple[int, str]:
        buf = ctypes.create_string_buffer(BUFSIZ)
        oldlen = ctypes.c_size_t(ctypes.sizeof(buf))
        freebsd_sysctl.libc.sysctl([0, 4] + oid, buf, oldlen)

        if oldlen.value < 4:
            raise Exception("response buffer too small")
        result = buf.raw[:oldlen.value]
        kind, = struct.unpack("I", result[:4])
        null_pos = result.find(b"\x00", 4)
        fmt = result[4:null_pos].decode()
        return (kind, fmt)

    @staticmethod
    def query_size(
        oid: typing.List[int],
        ctl_type: freebsd_sysctl.types.CtlType
    ) -> int:
        oldlen = ctypes.c_size_t()
        freebsd_sysctl.libc.sysctl(oid, None, oldlen)
        return max(oldlen.value, ctl_type.min_size)

    @staticmethod
    def query_value(
        oid: typing.List[int],
        size: int,
        ctl_type: freebsd_sysctl.types.CtlType
    ) -> bytes:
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
        oid: typing.List[int]
    ) -> str:
        buf = ctypes.create_string_buffer(BUFSIZ)
        oldlen = ctypes.c_size_t(ctypes.sizeof(buf))
        freebsd_sysctl.libc.sysctl([0, 5] + oid, buf, oldlen)
        return buf.value.decode()

    @staticmethod
    def query_next(oid: typing.List[int]) -> bytes:
        buf = (ctypes.c_int * CTL_MAXNAME)()
        oldlen = ctypes.c_size_t(ctypes.sizeof(buf))
        freebsd_sysctl.libc.sysctl([0, 2] + oid, buf, oldlen)

        oid_length = int(oldlen.value / ctypes.sizeof(ctypes.c_int))
        return buf[0:oid_length]

    @property
    def ctl_type(self) -> freebsd_sysctl.types.CtlType:
        return self.get_ctl_type(self.kind, self.fmt)

    @staticmethod
    def get_ctl_type(
        kind: int,
        fmt: bytes
    ) -> freebsd_sysctl.types.CtlType:
        return freebsd_sysctl.types.identify_type(kind, fmt)

    def has_flag(self, flag: int) -> bool:
        """Return is the sysctl has a certain flag."""
        return (self.kind & flag == flag) is True
