#!/usr/bin/env bash
# Private development build on a fresh external workspace. Run from repo root.
set -euo pipefail
: "${ML32:?}" "${SPARK_HOME:?}" "${JAVA_HOME:?}" "${TMPDIR:?}"
test ! -e work
test "$(uname -s)" = Darwin
test "$(uname -m)" = arm64
for folder in "$PWD" "$HOME" "$TMPDIR"; do
    case "$(cd "$folder" && pwd -P)/" in
        /Volumes/Aurora/*) ;;
        *) echo "Use an external workspace, HOME and TMPDIR on Aurora" >&2; exit 2 ;;
    esac
done
python3 -B stability/check_loader_sources.py
export PYTHONDONTWRITEBYTECODE=1 COPYFILE_DISABLE=1
export SPARK_LOCAL_DIRS="$TMPDIR" CLANG_MODULE_CACHE_PATH="$TMPDIR/clang"
export JAVA_TOOL_OPTIONS="-Djava.io.tmpdir=$TMPDIR -Duser.home=$HOME -XX:-UsePerfData"
export PYTHONPATH="$PWD/research:$PWD/adaptive:$PWD/roles:$PWD/stability:$PWD/discovery${PYTHONPATH:+:$PYTHONPATH}"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export PATH="$JAVA_HOME/bin:$PATH"
mkdir -p work/{early,ad,roles,dispatch}
python3 -Bu research/prepare.py "$ML32" work 50 70 80
mv work/50 work/early/50
sed 's/Seq(false,true)/Seq(true)/' research/ImplicitStudy.scala >work/Signed.scala
python3 -B - <<'PY'
from pathlib import Path
p=Path("work/Signed.scala")
s=p.read_text()
a=s.index("          model.userFactors.write")
b=s.index("          train.unpersist")
Path("work/Direct.scala").write_text(s[:a]+'''          def emit(df:org.apache.spark.sql.DataFrame, suffix:String):Unit={
            val file=new java.io.File(s"$dir/$variant$seed-$suffix.bin")
            require(file.createNewFile())
            val out=new java.io.DataOutputStream(new java.io.BufferedOutputStream(new java.io.FileOutputStream(file)))
            try df.collect().foreach{row=>
              out.writeInt(row.getInt(0))
              val f=row.getSeq[Float](1)
              require(f.size==16)
              f.foreach(x=>out.writeFloat(x))
            } finally out.close()
          }
          emit(model.userFactors,"users")
          emit(model.itemFactors,"items")
'''+s[b:])
PY
cat >work/convert.py <<'PY'
import numpy as np, pyarrow as pa, pyarrow.parquet as pq,sys
from pathlib import Path
for key in ("users","items"):
    p=Path(sys.argv[1])/("Signed42-"+key)
    b=p.with_suffix(".bin")
    assert b.stat().st_size%68==0
    x=np.fromfile(b,dtype=[("id",">i4"),("v",">f4",(16,))])
    assert len(x)>0 and len(np.unique(x["id"]))==len(x) and np.isfinite(x["v"]).all()
    p.mkdir()
    a=pa.ListArray.from_arrays(np.arange(len(x)+1,dtype="i4")*16,pa.array(x["v"].astype("f4").ravel()))
    pq.write_table(pa.table({"id":x["id"].astype("i4"),"features":a}),p/"part.parquet")
    y=pq.read_table(p)
    np.testing.assert_array_equal(y["features"].combine_chunks().values.to_numpy(),x["v"].ravel())
    np.testing.assert_array_equal(y["id"].to_numpy(),x["id"])
    print(key,len(x))
PY
sed 's@research/ImplicitStudy.scala@work/Direct.scala@' research/spark.sh >work/direct.sh
sed '/    for seed in \[42, 17, 73\]/,/    stage("ALS")/d' adaptive/index.py >work/index42.py
flags=(-std=c++17 -O3 -ffp-contract=off -fno-fast-math -fPIC -shared)
clang++ "${flags[@]}" adaptive/score.cpp -o work/ad/score.so
clang++ "${flags[@]}" stability/select100.cpp -o work/dispatch/select100.so
# Match arm64 NumPy einsum. This exception applies only to the private W kernel.
clang++ -O3 -std=c++17 -fPIC -shared -fno-fast-math -ffp-contract=fast \
    stability/stream.cpp -o work/dispatch/stream.so
python3 -Bu work/index42.py "$ML32" work/early/50 work/70 work/80 >work/index.log 2>&1
for w in 50 70 80; do
    dir=work/$w
    if [ "$w" = 50 ]; then dir=work/early/50; fi
    ALS_SEED=42 bash work/direct.sh "$dir" >work/direct-$w.log 2>&1
    python3 -Bu work/convert.py "$dir" >>work/direct-$w.log 2>&1
    python3 -Bu roles/recover.py $w >work/recover$w.log 2>&1
    if [ "$w" = 50 ]; then
        python3 -Bu adaptive/ranking.py full 50:42 >work/dispatch/full.log 2>&1
    fi
done
python3 -Bu stability/bridge_reference.py work/dispatch >work/dispatch/reference.log 2>&1
python3 -B stability/display_guard.py record >work/dispatch/mac-display.json
python3 -Bu discovery/check_mac_sum.py
python3 -B discovery/mac_candidate.py build
