#!/usr/bin/env python3
"""Remove this project's installed files and restore its system configuration."""
import argparse
from lb020.installation import main as install_main


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="preview removal without modifying anything; use sudo")
    parser.add_argument("--user", help="original desktop user")
    parser.add_argument("--user-config", help="original desktop user's XDG configuration directory")
    args = parser.parse_args(argv)
    forwarded = ["--purge", "--check" if args.check else "--uninstall"]
    for name in ("user", "user_config"):
        value = getattr(args, name)
        if value is not None:
            forwarded += ["--" + name.replace("_", "-"), value]
    return install_main(forwarded)


if __name__ == "__main__":
    raise SystemExit(main())
