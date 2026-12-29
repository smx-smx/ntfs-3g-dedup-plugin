# NTFS Deduplication 0x0103 regression tests

These tests exercise selected C functions and structure declarations
directly extracted from the checked-out `src/dedup.c`. The harness
compiles them with mocked NTFS and stream I/O, AddressSanitizer and
UndefinedBehaviorSanitizer. It never mounts a volume or changes the
source code.

## Run

From the repository root, on little-endian Linux with Python 3 and
GCC plus its ASan and UBSan runtimes:

```sh
python3 -B tests/dedup103/run.py
```

On Fedora, the GCC sanitizer runtime packages are `libasan` and
`libubsan`. Use `CC` to select another compatible C compiler.
If necessary, specify another checkout's C source using `--source`.

## Coverage

- Deterministically generated, synthetic single- and five-segment
  FeRp/RbRp/DdRp fixtures with valid nested CRCs.
- All four 1 GiB segment boundaries, including the 4 GiB boundary.
- Correct descriptor and stream selection, EOF, short reads and errors.
- CRC corruption, malformed offsets/sizes, gaps, truncations and bit flips.
- Actual shared stream/page reader functions with mock I/O:
  overlapping SMAP windows, final partial window, offsets above 4 GiB,
  short preads, failed inode/attribute opens and data read errors.

Fixtures are constructed from scratch during each run and stored in
a temporary directory. They contain invented GUIDs, stream identifiers
and logical sizes, not extracts from any real filesystem. Unknown
metadata fields use synthetic filler values. No real file contents or
chunkstore samples are required.

The earlier private field-validation fixtures and historical baseline
parser comparison are deliberately not included in this public harness.

## Scope

This is a focused unit/regression test, not a complete driver build,
real-volume I/O test, decompressor test or test of all legacy formats.
It does not replace the field validation report in
`docs/field-validation/20261229/public/`.

GPL-2.0-or-later; production C is extracted from the upstream-derived
source and retains its original licensing.

In ptrace-constrained environments where LeakSanitizer cannot start,
`ASAN_OPTIONS=detect_leaks=0 python3 -B tests/dedup103/run.py` leaves
AddressSanitizer and UndefinedBehaviorSanitizer enabled but disables
leak checking. Prefer the normal invocation on a regular host.
