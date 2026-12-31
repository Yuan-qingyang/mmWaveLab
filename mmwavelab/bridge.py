"""Explicit export of a local, reproducible analysis window."""
import json
from pathlib import Path
from scipy.io import savemat
from . import __version__

PYTHON_SCRIPT = '''"""Run with the Python environment containing mmwavelab."""
import json
from pathlib import Path
from scipy.io import loadmat,savemat
import numpy as np
from mmwavelab.pipeline import Pipeline
from mmwavelab.plugins import load
import sys
for plugin in sys.argv[1:]:
    load(plugin)  # only provide trusted local files
root=Path(__file__).resolve().parent
cfg=json.loads((root/"workflow.json").read_text(encoding="utf8"))
source=loadmat(root/"window.mat")
cube=source["cube"]
if cfg["single"]:cube=cube.reshape(-1)
nodes=Pipeline(cfg["nodes"]).evaluate(cube,fs=cfg["hz"])
a,b=[nodes[i] for i in cfg["pins"]]
np.testing.assert_allclose(a,source["expected_a"].ravel(),rtol=1e-5,atol=1e-7)
np.testing.assert_allclose(b,source["expected_b"].ravel(),rtol=1e-5,atol=1e-7)
savemat(root/"replayed.mat",dict(a=a,b=b,t=source["t"]),oned_as="column")
print("Verified A/B replay")
'''

MATLAB_SCRIPT = """% MATLAB preview of the local snapshot. Run replay.py first to compare outputs.
root = fileparts(mfilename('fullpath'));
s = load(fullfile(root, 'window.mat'));
config = jsondecode(fileread(fullfile(root,'workflow.json')));
assert(numel(s.t)==numel(s.expected_a));
if isfile(fullfile(root,'replayed.mat'))
    check = load(fullfile(root,'replayed.mat'));
    assert(max(abs(check.a(:)-s.expected_a(:))) < 1e-5);
    assert(max(abs(check.b(:)-s.expected_b(:))) < 1e-5);
    disp('Verified Python and MATLAB exchange');
end
if usejava('desktop')
    figure; tiledlayout(2,1);
    nexttile; plot(s.t, s.expected_a); ylabel('A (rad)');
    nexttile; plot(s.t, s.expected_b); ylabel('B (rad)'); xlabel('Time (s)');
end
"""


def export_session(folder, state, cube, outputs, hz, pos):
    import numpy as np

    root = Path(folder)
    root.mkdir()
    cfg = dict(state, hz=hz, single=cube.ndim == 1, app_version=__version__)
    (root / "workflow.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf8")
    a, b = state["pins"]
    savemat(
        root / "window.mat",
        dict(
            cube=cube,
            t=(pos + 1 - len(cube) + np.arange(len(cube))) / hz,
            expected_a=outputs[a],
            expected_b=outputs[b],
            **{f"node_{i}": v for i, v in outputs.items()},
        ),
        oned_as="column",
    )
    (root / "replay.py").write_text(PYTHON_SCRIPT, encoding="utf8")
    (root / "inspect_window.m").write_text(MATLAB_SCRIPT, encoding="utf8")
