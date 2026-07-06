## 0.1.0

The version jumps from 0.0.7 because behavior changed:
unknown sysctl names raise errors, values are re-read on each access, and OPAQUE values return complete bytes.
The 0.0.8 that main carried since 2020 was never published.

### Added

- [Continuous integration](https://github.com/gronke/py-freebsd_sysctl/issues/5) on GitHub Actions, with a QEMU harness that runs the test suite on FreeBSD 14.4 and 15.1 and doubles as a local test runner on Linux.
- PEP 561 `py.typed` marker, so type checkers see the inline annotations.
- Missing sysctl flags `NEEDGIANT`, `MASK_SECURE`, `SHIFT_SECURE` and `SECURE1`-`SECURE3`.

### Changed

- [Values are read from the kernel on each access instead of being memoized.](https://github.com/gronke/py-freebsd_sysctl/pull/19)
- Unknown sysctl names and OIDs raise `OSError` with `ENOENT` instead of returning a zero-filled OID.
- Packaging metadata lives in `pyproject.toml` with an SPDX license expression; Python 3.10 is the minimum supported version.
- Static analysis via ruff and mypy.

### Fixed

- [OPAQUE and STRUCT values were truncated at the first NUL byte.](https://github.com/gronke/py-freebsd_sysctl/issues/20)
- sysctl(3) was called without a prototype: lengths were passed as `int*` where `size_t*` is expected, and `query_size()` omitted the sixth argument.
- The `SECURE` flag was shadowed by the secure-level bit mask.
- [The test suite failed on current FreeBSD releases.](https://github.com/gronke/py-freebsd_sysctl/issues/15)
- Reads retry with a grown buffer when a value grows between the size query and the read.
