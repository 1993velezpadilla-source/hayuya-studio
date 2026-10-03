from pathlib import Path

import threedh.backends.triposg as triposg_module
from threedh.backends.triposg import TripoSGBackend
from threedh.models import GenerationRequest


def _fixture_backend(tmp_path):
    vendor = tmp_path / "vendor"
    script = vendor / "TripoSG" / "scripts" / "inference_triposg.py"
    script.parent.mkdir(parents=True)
    script.write_text("# fixture", encoding="utf-8")
    return vendor


def _fake_runner(seen):
    def fake_run(cmd, *, cwd, env=None, timeout=60 * 60):
        seen["cmd"] = cmd
        seen["cwd"] = cwd
        output = Path(cmd[cmd.index("--output-path") + 1])
        output.write_bytes(b"glb-fixture")
        return "ok"

    return fake_run


def test_triposg_passes_seed_to_official_cli(tmp_path, monkeypatch):
    vendor = _fixture_backend(tmp_path)
    image = tmp_path / "input.png"
    image.write_bytes(b"fixture")
    work = tmp_path / "work"
    work.mkdir()

    seen = {}
    monkeypatch.setattr(triposg_module, "run_checked", _fake_runner(seen))

    backend = TripoSGBackend(vendor)
    request = GenerationRequest(images=[image], output_dir=tmp_path / "out")
    result = backend.generate(request, seed=37, work_dir=work)

    cmd = seen["cmd"]
    assert cmd[cmd.index("--seed") + 1] == "37"
    assert cmd[cmd.index("--faces") + 1] == "-1"
    assert result.seed == 37
    assert result.mesh_path.is_file()


def test_triposg_lane_uses_requested_input_view(tmp_path, monkeypatch):
    vendor = _fixture_backend(tmp_path)
    images = []
    for index in range(3):
        image = tmp_path / f"input-{index}.png"
        image.write_bytes(b"fixture")
        images.append(image)
    work = tmp_path / "work"
    work.mkdir()

    seen = {}
    monkeypatch.setattr(triposg_module, "run_checked", _fake_runner(seen))

    backend = TripoSGBackend(vendor, image_index=2)
    request = GenerationRequest(images=images, output_dir=tmp_path / "out")
    result = backend.generate(request, seed=13, work_dir=work)

    cmd = seen["cmd"]
    assert Path(cmd[cmd.index("--image-input") + 1]) == images[2].resolve()
    assert result.backend == "triposg-v2"
    assert result.metadata["source_image_index"] == 2
