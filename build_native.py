"""Build an optional, local CPU library with GCC. No Python headers needed."""
import os
from pathlib import Path
import shutil
import subprocess


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    compiler = shutil.which("g++")
    if not compiler:
        raise SystemExit("g++ missing. Install a C++17 compiler or use the NumPy backend.")
    flags = ["-static-libgcc", "-static-libstdc++"] if os.name == "nt" else ["-fPIC"]
    out = root / "mmwavelab" / ("_adc_v1.dll" if os.name == "nt" else "_adc_v1.so")
    env = os.environ.copy()
    env["PATH"] = str(Path(compiler).parent) + os.pathsep + env["PATH"]
    subprocess.run([compiler, "-O3", "-std=c++17", "-march=native", "-shared", *flags,
                    str(root / "native/adc.cpp"), "-o", str(out)], env=env, check=True)
    print(out)
