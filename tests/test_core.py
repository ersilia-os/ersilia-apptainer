import pytest

from ersilia_apptainer import creator as creator_module
from ersilia_apptainer.creator import (
    ErsiliaApptainerCreator,
    _parse_major_version,
    find_container_binary,
)


def _which(available):
    return lambda name: f"/usr/bin/{name}" if name in available else None


@pytest.fixture
def with_apptainer(monkeypatch):
    monkeypatch.setattr(creator_module.shutil, "which", _which({"apptainer"}))


def test_parse_major_version():
    assert _parse_major_version("v2.3.2") == "v2"
    assert _parse_major_version("1.0.0") == "v1"
    with pytest.raises(ValueError):
        _parse_major_version("latest")


@pytest.mark.parametrize(
    "available, expected",
    [
        ({"apptainer", "singularity"}, "apptainer"),
        ({"apptainer"}, "apptainer"),
        ({"singularity"}, "singularity"),
    ],
)
def test_find_container_binary(monkeypatch, available, expected):
    monkeypatch.setattr(creator_module.shutil, "which", _which(available))
    assert find_container_binary() == expected


def test_find_container_binary_missing(monkeypatch):
    monkeypatch.setattr(creator_module.shutil, "which", _which(set()))
    with pytest.raises(RuntimeError):
        find_container_binary()


def test_def_content_dockerhub(with_apptainer, tmp_path):
    c = ErsiliaApptainerCreator("eos2xeq", "v1.0.0", output_dir=str(tmp_path))
    assert c.def_content.startswith(
        "Bootstrap: docker\nFrom: ersiliaos/eos2xeq:v1.0.0\n\n%post\n"
    )
    assert c.sif_name == "eos2xeq_v1.sif"


def test_def_content_docker_archive(with_apptainer, tmp_path):
    archive = tmp_path / "eos2xeq.tar"
    archive.write_bytes(b"")
    c = ErsiliaApptainerCreator(
        "eos2xeq", "v1.0.0", output_dir=str(tmp_path), docker_archive=str(archive)
    )
    assert c.def_content.startswith(
        f"Bootstrap: docker-archive\nFrom: {archive.resolve()}\n\n%post\n"
    )
    # The post-install layout is shared between both sources
    default = ErsiliaApptainerCreator("eos2xeq", "v1.0.0", output_dir=str(tmp_path))
    assert c.def_content.split("%post", 1)[1] == default.def_content.split("%post", 1)[1]


def test_docker_archive_missing(with_apptainer, tmp_path):
    with pytest.raises(FileNotFoundError):
        ErsiliaApptainerCreator(
            "eos2xeq", "v1.0.0", output_dir=str(tmp_path),
            docker_archive=str(tmp_path / "missing.tar"),
        )
