import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
import platform
import shlex
import struct

def command(argv, limit=16000):
    if not shutil.which(argv[0]):
        return {"available": False}
    try:
        result = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=5)
        return {"available": True, "returncode": result.returncode,
                "stdout": result.stdout[:limit].strip(), "stderr": result.stderr[:limit].strip()}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": True, "error": str(exc)}


@dataclass(frozen=True)
class Host:
    model: str
    family: str
    codename: str
    architecture: str
    user_bits: int
    kernel: str
    boot_dir: str
    initramfs_name: str
    desktop_available: bool

    def as_dict(self):
        return asdict(self)


def parse_os_release(text):
    result = {}
    for line in text.splitlines():
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            parts = shlex.split(value)
            result[key] = parts[0] if parts else ""
    return result


def classify_model(model):
    if model.startswith("Raspberry Pi Zero 2 W"):
        return "zero2w"
    for prefix, family in (("Raspberry Pi 3 Model", "pi3"),
                           ("Raspberry Pi 4 Model", "pi4"), ("Raspberry Pi 5 Model", "pi5")):
        if model.startswith(prefix):
            return family
    raise ValueError(f"Unsupported Raspberry Pi model: {model}")


def choose_initramfs(kernel, architecture, family):
    if "2712" in kernel:
        return "initramfs_2712"
    if architecture == "arm64" or "v8" in kernel:
        return "initramfs8"
    if "v7l" in kernel or family == "pi4":
        return "initramfs7l"
    return "initramfs7"


def detect(root=Path("/"), architecture=None, bits=None, kernel=None):
    root = Path(root)
    model_file = root / "proc/device-tree/model"
    if not model_file.is_file():
        model_file = root / "sys/firmware/devicetree/base/model"
    model = model_file.read_text(encoding="utf-8").rstrip("\0\n")
    family = classify_model(model)
    release = parse_os_release((root / "etc/os-release").read_text(encoding="utf-8"))
    codename = release.get("VERSION_CODENAME")
    if codename not in {"bookworm", "trixie"} or release.get("ID") not in {"debian", "raspbian"}:
        raise ValueError("This installer targets Raspberry Pi OS Bookworm or Trixie")
    if architecture is None:
        architecture = subprocess.run(["dpkg", "--print-architecture"], check=True,
            capture_output=True, text=True).stdout.strip()
    bits = bits if bits is not None else struct.calcsize("P") * 8
    if (architecture, bits) not in {("arm64", 64), ("armhf", 32)}:
        raise ValueError(f"Unsupported userspace: {architecture}, {bits}-bit")
    kernel = kernel if kernel is not None else platform.release()
    # These are the standard Pi OS layouts. Custom kernels/prefixes are checked
    # separately before any boot mutation.
    boot = next((path for path in (root / "boot/firmware", root / "boot")
                 if (path / "config.txt").is_file()), None)
    if boot is None:
        raise ValueError("No Raspberry Pi OS boot config found")
    return Host(model, family, codename, architecture, bits, kernel,
                str(boot), choose_initramfs(kernel, architecture, family),
                (root / "usr/bin/labwc").is_file())
