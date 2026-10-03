from pathlib import Path

import threedh.backends.triposg as triposg_module
from threedh.backends.triposg import TripoSGBackend
from threedh.models import GenerationRequest


def test_triposg_passes_seed_to_official_cli(tmp_path, monkeypatch):
    vendor = tmp_path / "vendor"
    script = vendor / "TripoSG" / "scripts" / "inference_triposg.py"
    script.parent.mkdir(parents=True)
    script.write_text("# fixture", encoding="utf-8")

    image = tmp_path / "input.png"
    image.write_bytes(b"fixture")
    work = tmp_path / "work"
    work.mkdir()

    seen = {}

    def fake_run(cmd, *, cwd, env=None, timeout=60 * 60):
        seen["cmd"] = cmd
        seen["cwd"] = cwd
        output = Path(cmd[cmd.index("--output-path") + 1])
        output.write_bytes(b"glb-fixture")
        return "ok"

    monkeypatch.setattr(triposg_module, "run_checked", fake_run)

    backend = TripoSGBackend(vendor)
    request = GenerationRequest(images=[image], output_dir=tmp_path / "out")
    result = backend.generate(request, seed=37, work_dir=work)

    cmd = seen["cmd"]
    assert cmd[cmd.index("--seed") + 1] == "37"
    assert cmd[cmd.index("--faces") + 1] == str(request.target_faces)
    assert result.seed == 37
    assert result.mesh_path.is_file()
