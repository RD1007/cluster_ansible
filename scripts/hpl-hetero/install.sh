#!/usr/bin/env bash
# Build CPU HPL 2.3 natively (no container) against the host Open MPI, for
# hpl-hetero.sbatch. Run once, on a cluster node (same CPUs as the nodes that will
# run it), with write access to PREFIX (default under /apps, which every node mounts):
#
#   scripts/hpl-hetero/install.sh                                  # AOCL-BLIS (cluster)
#   BLAS=openblas OPENBLAS_PREFIX=/path scripts/hpl-hetero/install.sh
#
# BLAS=blis builds AMD's BLIS (AOCL-5.3, same pin as hpl-ansible's hpl-cpu.def,
# amdzen: picks the Zen 5 kernels at run time). Writes PREFIX/bin/xhpl and
# PREFIX/env.sh, then runs a tiny 1-rank HPL to check the binary works.
set -euo pipefail
# Artifact defaults are synchronized by scripts/sync-hpl-pins.py.

HPL_VERSION=2.3
HPL_SHA256=32c5c17d22330e6f2337b681aded51637fb6008d3f0eb7c277b163fadd612830
BLIS_TAG=AOCL-5.3
BLIS_COMMIT=9212e3b464ef3310b093d4405222ec79afd147b4
BLAS=${BLAS:-blis}                          # blis or openblas
PREFIX=${PREFIX:-/apps/hpl/$HPL_VERSION-$BLAS}
# Host software (roles/gcc_openmpi, roles/libfabric_cpu on the cluster)
MPI_PREFIX=${MPI_PREFIX:-/apps/openmpi/5.0.8}
GCC_PREFIX=${GCC_PREFIX-/apps/gcc-13.4.0}   # "" = gcc from PATH
OPENBLAS_PREFIX=${OPENBLAS_PREFIX:-}
# AVX-512, any vendor. HPL's own code barely matters; the BLAS picks its kernels itself.
MARCH=${MARCH:-x86-64-v4}
JOBS=${JOBS:-$(nproc)}
SKIP_TEST=${SKIP_TEST:-0}

die() { echo "ERROR: $*" >&2; exit 1; }

[[ -x $MPI_PREFIX/bin/mpicc ]] || die "no mpicc in MPI_PREFIX=$MPI_PREFIX"
[[ -z $GCC_PREFIX || -x $GCC_PREFIX/bin/gcc ]] || die "no gcc in GCC_PREFIX=$GCC_PREFIX (set GCC_PREFIX= for gcc on PATH)"
case $BLAS in
    blis) ;;
    openblas) [[ -n $OPENBLAS_PREFIX && -d $OPENBLAS_PREFIX/lib ]] || die "BLAS=openblas needs OPENBLAS_PREFIX" ;;
    *) die "BLAS must be blis or openblas" ;;
esac

export PATH=$MPI_PREFIX/bin${GCC_PREFIX:+:$GCC_PREFIX/bin}:$PATH
export LD_LIBRARY_PATH=$MPI_PREFIX/lib${GCC_PREFIX:+:$GCC_PREFIX/lib64}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
CC_IN_MPICC=$(mpicc --showme:command 2>/dev/null || echo "?")
echo "mpicc: $(command -v mpicc) -> $CC_IN_MPICC ($($CC_IN_MPICC -dumpfullversion 2>/dev/null || echo '?'))"

WORK=$(mktemp -d "${TMPDIR:-/tmp}/hpl-build.XXXXXX")
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$PREFIX/bin"

# --- BLAS ----------------------------------------------------------------------------
if [[ $BLAS == blis ]]; then
    BLIS_DIR=$PREFIX/blis
    if [[ -e $BLIS_DIR/lib/libblis-mt.so || -e $BLIS_DIR/lib/libblis.so ]]; then
        echo "BLIS already in $BLIS_DIR"
    else
        echo "building AMD BLIS $BLIS_TAG (~5-10 min)"
        git -c advice.detachedHead=false clone -q --depth 1 --branch "$BLIS_TAG" https://github.com/amd/blis "$WORK/blis"
        [[ $(git -C "$WORK/blis" rev-parse HEAD) == "$BLIS_COMMIT" ]] \
            || die "$BLIS_TAG is $(git -C "$WORK/blis" rev-parse HEAD), expected $BLIS_COMMIT"
        # BLIS reads the compiler from CC in the environment
        (cd "$WORK/blis" && CC=$CC_IN_MPICC ./configure --prefix="$BLIS_DIR" \
            --enable-cblas --enable-threading=openmp amdzen > configure.log \
            && make -j"$JOBS" > make.log && make install > install.log) \
            || die "BLIS build failed (logs in $WORK/blis; rerun with TMPDIR set to keep them)"
    fi
    lib=blis-mt; [[ -e $BLIS_DIR/lib/libblis-mt.so ]] || lib=blis
    LIBS="-L$BLIS_DIR/lib -Wl,-rpath,$BLIS_DIR/lib -l$lib -lm -lpthread"
    BLAS_LIB_DIR=$BLIS_DIR/lib
else
    LIBS="-L$OPENBLAS_PREFIX/lib -Wl,-rpath,$OPENBLAS_PREFIX/lib -lopenblas -lm -lpthread"
    BLAS_LIB_DIR=$OPENBLAS_PREFIX/lib
fi

# --- HPL -----------------------------------------------------------------------------
echo "building HPL $HPL_VERSION with $BLAS"
curl -fsSL "https://netlib.org/benchmark/hpl/hpl-$HPL_VERSION.tar.gz" -o "$WORK/hpl.tgz"
echo "$HPL_SHA256  $WORK/hpl.tgz" | sha256sum -c --quiet - || die "HPL checksum mismatch"
mkdir "$WORK/hpl"
tar xzf "$WORK/hpl.tgz" -C "$WORK/hpl" --strip-components=1
# HPL 2.3's configure ignores LIBS and probes its own BLAS list (and would link a
# system OpenBLAS if it finds one). Make its first probe exactly our library (the
# list is a heredoc of key=value lines, so no quotes).
sed -i "s|^name1=OpenBLAS|name1=Selected BLAS|; s|^libs1=.*|libs1=$LIBS|" "$WORK/hpl/configure"
(cd "$WORK/hpl" && ./configure CC=mpicc CFLAGS="-O3 -march=$MARCH -fopenmp" \
    LDFLAGS="-fopenmp" LIBS="$LIBS" > configure.log 2>&1 && make -j"$JOBS" > make.log 2>&1) \
    || { tail -20 "$WORK/hpl/configure.log" "$WORK/hpl/make.log" 2>/dev/null; die "HPL build failed"; }
install -m 755 "$WORK/hpl/testing/xhpl" "$PREFIX/bin/xhpl"

# --- checks --------------------------------------------------------------------------
ldd "$PREFIX/bin/xhpl" | grep -q 'not found' && { ldd "$PREFIX/bin/xhpl"; die "xhpl has missing libraries"; }
if [[ $BLAS == blis ]]; then
    ldd "$PREFIX/bin/xhpl" | grep -qi openblas && die "xhpl linked OpenBLAS instead of BLIS"
    ldd "$PREFIX/bin/xhpl" | grep -qi libblis || die "xhpl isn't linked against BLIS"
fi
ldd "$PREFIX/bin/xhpl" | grep -E 'libmpi|blis|openblas|gomp' | sed 's/^/  /'

cat > "$PREFIX/env.sh" <<EOF
# Written by scripts/hpl-hetero/install.sh. Source before running \$HPL_PREFIX/bin/xhpl.
export HPL_PREFIX=$PREFIX
export HPL_BLAS=$BLAS
export PATH=$MPI_PREFIX/bin${GCC_PREFIX:+:$GCC_PREFIX/bin}\${PATH:+:\$PATH}
export LD_LIBRARY_PATH=$MPI_PREFIX/lib${GCC_PREFIX:+:$GCC_PREFIX/lib64}:$BLAS_LIB_DIR\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}
EOF
echo "wrote $PREFIX/env.sh"

# Transports this Open MPI has: hpl-hetero.sbatch's NET=opx needs mtl ofi, NET=ucx pml ucx
comps=$(ompi_info 2>/dev/null | grep -E 'MCA (pml|mtl):' | awk '{print $2 $3}' | tr -d ':' | tr '\n' ' ')
echo "Open MPI pml/mtl components: ${comps:-?}"
[[ $comps == *mtlofi* ]] || echo "WARNING: no mtl ofi in this Open MPI: NET=opx won't work"

# Tiny run: one rank, 2 threads, N=2000. Proves the binary, BLAS and MPI start up.
if [[ $SKIP_TEST != 1 ]]; then
    mkdir "$WORK/run"
    python3 - "$WORK/run/HPL.dat" <<'PY'
import sys
open(sys.argv[1], "w").write("""HPLinpack benchmark input file
install.sh check
HPL.out      output file name (if any)
6            device out (6=stdout,7=stderr,file)
1            # of problems sizes (N)
2000         Ns
1            # of NBs
128          NBs
0            PMAP process mapping (0=Row-,1=Column-major)
1            # of process grids (P x Q)
1            Ps
1            Qs
16.0         threshold
1            # of panel fact
2            PFACTs (0=left, 1=Crout, 2=Right)
1            # of recursive stopping criterium
4            NBMINs (>= 1)
1            # of panels in recursion
2            NDIVs
1            # of recursive panel fact.
1            RFACTs (0=left, 1=Crout, 2=Right)
1            # of broadcast
1            BCASTs (0=1rg,1=1rM,2=2rg,3=2rM,4=Lng,5=LnM)
1            # of lookahead depth
1            DEPTHs (>=0)
2            SWAP (0=bin-exch,1=long,2=mix)
64           swapping threshold
0            L1 in (0=transposed,1=no-transposed) form
0            U  in (0=transposed,1=no-transposed) form
1            Equilibration (0=no,1=yes)
8            memory alignment in double (> 0)
""")
PY
    # one rank, no network: this is about the binary
    if (cd "$WORK/run" && OMP_NUM_THREADS=2 OMPI_MCA_pml=ob1 OMPI_MCA_btl=self \
            timeout 120 mpirun --oversubscribe -np 1 "$PREFIX/bin/xhpl" > xhpl.log 2>&1) \
            && grep -q PASSED "$WORK/run/xhpl.log"; then
        echo "test run: $(grep -E '^W[RC]' "$WORK/run/xhpl.log" | head -1)  PASSED"
    else
        cat "$WORK/run/xhpl.log" || true
        die "1-rank test run failed (SKIP_TEST=1 skips it)"
    fi
fi
echo "installed: $PREFIX/bin/xhpl   (hpl-hetero.sbatch: HPL_PREFIX=$PREFIX)"
