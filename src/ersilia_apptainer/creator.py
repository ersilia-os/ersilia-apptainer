import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from ersilia_apptainer.logger import logger

DEF_HEADER_DOCKERHUB = """\
Bootstrap: docker
From: ersiliaos/{model_id}:{version}
"""

# Build from a `docker save` tarball instead of pulling from a registry, so
# private models never need to be pushed anywhere.
DEF_HEADER_ARCHIVE = """\
Bootstrap: docker-archive
From: {archive}
"""

DEF_BODY = """\

%post
    # Move the bundles to a world-readable location
    mkdir -p /opt/ersilia
    mv /root/bundles /opt/ersilia/bundles
    mv /root/model /opt/ersilia/model

    # Some models (e.g. lazyqsar-based) ship cached descriptors under
    # /root/.lazyqsar. When present, make them world-readable. Gated on
    # existence so this is a safe no-op for all other models.
    if [ -d /root/.lazyqsar ]; then
        chmod -R 755 /root/.lazyqsar
    fi

    # Ensure every user has read/execute permissions
    chmod -R 755 /opt/ersilia

    # Optional: Update environment variables if the model expects them
    export ERSILIA_PATH=/opt/ersilia

%environment
    export ERSILIA_PATH=/opt/ersilia
    # Pin HOME=/root only for models carrying the lazyqsar cache, so the
    # model resolves ~/.lazyqsar to /root/.lazyqsar at runtime. No effect
    # on other models.
    [ -d /root/.lazyqsar ] && export HOME=/root || true
"""


def find_container_binary() -> str:
    """
    Return the Apptainer/Singularity executable available in PATH.
    Apptainer installs usually ship a `singularity` alias, but not always.
    """
    for name in ("apptainer", "singularity"):
        if shutil.which(name) is not None:
            return name
    raise RuntimeError(
        "Neither Apptainer nor Singularity is available in PATH. "
        "Please install one of them or load the appropriate module."
    )


def _parse_major_version(version: str) -> str:
    """
    Extract major version from a version string.
    Examples:
      'v2.3.2' -> 'v2'
      'v1.0.0' -> 'v1'
      '2.3.2'  -> 'v2'
    """
    # Strip leading 'v' for parsing, then re-add
    stripped = version.lstrip("v")
    match = re.match(r"^(\d+)", stripped)
    if not match:
        raise ValueError(f"Cannot parse major version from: {version!r}")
    return f"v{match.group(1)}"


class ErsiliaApptainerCreator:
    """
    Builds an Apptainer (.sif) image from an Ersilia Docker image on DockerHub.
    """

    def __init__(self, model: str, version: str, output_dir: str = ".", docker_archive: str = None):
        self.model = model
        self.version = version
        self.output_dir = Path(output_dir).expanduser().resolve()
        self.docker_archive = None
        if docker_archive is not None:
            archive = Path(docker_archive).expanduser().resolve()
            if not archive.is_file():
                raise FileNotFoundError(f"Docker archive not found: {archive}")
            self.docker_archive = str(archive)

        if not self.output_dir.exists():
            raise FileNotFoundError(f"Output directory does not exist: {self.output_dir}")
        if not os.access(self.output_dir, os.W_OK):
            raise PermissionError(f"Output directory is not writable: {self.output_dir}")

        self.binary = find_container_binary()

    @property
    def sif_name(self) -> str:
        major = _parse_major_version(self.version)
        return f"{self.model}_{major}.sif"

    @property
    def sif_path(self) -> Path:
        return self.output_dir / self.sif_name

    @property
    def def_content(self) -> str:
        if self.docker_archive is not None:
            header = DEF_HEADER_ARCHIVE.format(archive=self.docker_archive)
        else:
            header = DEF_HEADER_DOCKERHUB.format(model_id=self.model, version=self.version)
        return header + DEF_BODY

    def create(self) -> str:
        """
        Build the .sif image and return its path.
        """
        major = _parse_major_version(self.version)
        logger.info(f"Building SIF image for model [bold]{self.model}[/bold] version [bold]{self.version}[/bold] (major: {major})")
        if self.docker_archive is not None:
            logger.info(f"Docker source: [cyan]{self.docker_archive}[/cyan] (docker-archive)")
        else:
            logger.info(f"Docker source: [cyan]ersiliaos/{self.model}:{self.version}[/cyan]")
        logger.info(f"Output file:   [cyan]{self.sif_path}[/cyan]")

        with tempfile.TemporaryDirectory() as tmpdir:
            def_file = Path(tmpdir) / f"{self.model}.def"
            def_file.write_text(self.def_content)

            logger.debug(f"Definition file written to: {def_file}")

            cmd = [
                self.binary,
                "build",
                str(self.sif_path),
                str(def_file),
            ]

            with logger.status(
                f"Building [bold]{self.model}[/] image — this can take several minutes"
            ):
                result = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )

            if result.stdout:
                for line in result.stdout.splitlines():
                    logger.debug(line)

            if result.returncode != 0:
                logger.error(f"{self.binary} build failed")
                raise RuntimeError(
                    f"{self.binary} build failed (exit {result.returncode}).\n"
                    f"{result.stdout.strip()}"
                )

        logger.success(f"SIF image created successfully: {self.sif_path}")
        return str(self.sif_path)
