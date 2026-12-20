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

- `bus4_n4` SMT2: `sat` in <1 s (no model).
- `stm32 T30 n4`: `unknown` at 30 s (`-j8`).
- `stm32 T30 n8`: `unknown` at 120 s (`-j8`, plain) and 300 s (`-j8`,
  `--encoding-groups`).
- `fanout6 n32`: plain `-j8` `unknown` at 120 s; with
  `-j8 --encoding-groups` **`sat` in 34,932 s**.

## Model dump patch (`experiments/stpp_model_out.patch`)

The stock `stp-p` CLI prints only the answer. A small local patch enables
model production when `STPP_MODEL_OUT=<prefix>` is set and writes the root's
model (`solver->model().to_smt2()`) to `<prefix>.<slot>`:

```diff
-  result.set_bool("produce-models", false);
+  result.set_bool("produce-models", std::getenv("STPP_MODEL_OUT") != nullptr);
```

and in `BatchGroup.cpp` after a sat root answer:

```cpp
if (result.is_sat()) {
  const char* mo = std::getenv("STPP_MODEL_OUT");
  if (mo) {
    std::ofstream mf(std::string(mo) + "." + std::to_string(role));
    mf << solver->model().to_smt2();
  }
}
```

With this patch, `fanout6_n32` `sat` at 34,932 s yielded
`/tmp/model_fanout.0`; parsing the 762 model-core `define-fun`s (six unused
last-`l` variables default 0) and running `run_custom_cnf.verify` gave
`verify_ok=True` (stored in `results/runs/stpp_model_fanout6_n32_20261220.json`
and `.model`). `stm32 T30 n8` remained `unknown` (8 jobs/300 s, 16 jobs/240 s).
