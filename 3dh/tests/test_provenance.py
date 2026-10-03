from pathlib import Path

import threedh.provenance as provenance


def test_normalize_repo_handles_git_and_https():
    assert provenance._normalize_repo("git@github.com:VAST-AI-Research/TripoSG.git") == (
        provenance._normalize_repo("https://github.com/VAST-AI-Research/TripoSG")
    )


def test_missing_source_fails_closed(tmp_path):
    status = provenance.audit_source(
        "triposg",
        {
            "repo": "https://github.com/VAST-AI-Research/TripoSG.git",
            "commit": "deadbeef",
            "license_files": ["LICENSE"],
        },
        tmp_path,
        "TripoSG",
    )
    assert not status.ok
    assert status.message == "not installed"
