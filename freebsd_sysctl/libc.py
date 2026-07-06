# Copyright (c) 2020, Stefan Grönke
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
import os
import typing

try:
    dll = ctypes.CDLL("libc.so.7", use_errno=True)
except OSError:
    import ctypes.util
    dll = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)

_sysctl_prototype = None


def _sysctl() -> typing.Any:
    # sysctl(3) only exists in FreeBSD's libc, so the symbol is resolved on
    # first use to keep the module importable on other platforms.
    global _sysctl_prototype
    if _sysctl_prototype is None:
        prototype = dll.sysctl
        prototype.argtypes = [
            ctypes.POINTER(ctypes.c_int),
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_size_t),
            ctypes.c_void_p,
            ctypes.c_size_t
        ]
        prototype.restype = ctypes.c_int
        _sysctl_prototype = prototype
    return _sysctl_prototype


def sysctl(
    oid: typing.List[int],
    oldp: typing.Any=None,
    oldlen: typing.Optional[ctypes.c_size_t]=None,
    newp: typing.Any=None,
    newlen: int=0
) -> None:
    """Call sysctl(3) and raise OSError when it fails."""
    name = (ctypes.c_int * len(oid))(*oid)
    res = _sysctl()(
        name,
        len(oid),
        None if oldp is None else ctypes.cast(oldp, ctypes.c_void_p),
        None if oldlen is None else ctypes.byref(oldlen),
        None if newp is None else ctypes.cast(newp, ctypes.c_void_p),
        newlen
    )
    if res != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))
