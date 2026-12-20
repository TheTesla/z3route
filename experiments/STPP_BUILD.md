# STP-P build recipe (local experiment, 2026-12-20)

STP-P is not in the preinstalled STP 2.4.1 binary. A parallel build was made
under the Hermes scratch directory from STP master
`721e757ff54554b4f554db58dda51f4785bdff4d`:

```bash
git clone --depth 1 https://github.com/stp/stp.git stp-parallel-src
# configure (conda env stpbuild), CaDiCaL with clause import is required:
cmake ../stp-parallel-src -G "Unix Makefiles" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=.../x86_64-conda-linux-gnu-gcc \
  -DCMAKE_CXX_COMPILER=.../x86_64-conda-linux-gnu-g++ \
  -DSTP_BUILD_PARALLEL=ON -DENABLE_AUTO_DOWNLOAD=ON \
  -DUSE_CADICAL=ON -DUSE_MINISAT=OFF -DUSE_CRYPTOMINISAT=OFF \
  -DENABLE_TESTING=OFF -DBUILD_EXECUTABLES=ON \
  -DSTP_DEP_DIR=<scratch>/stp-p-deps \
  -DABC_DIR=<scratch>/abc-dir
cmake --build . --target stp-p -j12
```

Notes:
- `USE_CRYPTOMINISAT=OFF`: auto-downloaded CryptoMiniSat needs `gmpxx.h`
  (missing in the conda build env).
- `ABC_DIR` points at an existing ABC checkout/build:
  `src -> /home/stefan/tools/stp-src/lib/extlib-abc/src`,
  `lib/libabc-pic.a -> /home/stefan/tools/stp-src/build/lib/libabc-pic.a`.
  The default auto-download of `stp/abc` was still cloning after ~11 min
  (174 MB) and was stopped.
- Result binary: `<scratch>/stp-p-build2/stp-p` (STP 2.4.1, 1.2 MB).
- `stp-p` CLI prints only the answer (no model), so a `sat` answer cannot be
  counted as verified SAT without the API; the current experiments use it
  only for timing/answer exploration.

## Measured with this build

- `bus4_n4` SMT2: `sat` in <1 s (no model; not `verify_ok`).
- `stm32 T30 n4`: `unknown` at 30 s (`-j8`).
- `stm32 T30 n8`, `fanout6 n32`: `unknown` at 120 s (`-j8`, 2 processes).
