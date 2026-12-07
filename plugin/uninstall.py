#!/usr/bin/env python3
"""Uninstall: remove hooks and commands. Keeps handover files and event log unless --purge."""
import shutil
import sys

from _common import config_dir, data_dir, load_settings, save_settings, strip_ours


def main():
    cfg = config_dir()
    if (cfg / "settings.json").exists():
        settings = load_settings(cfg)
        strip_ours(settings)
        save_settings(cfg, settings)
    (cfg / "commands" / "handover.md").unlink(missing_ok=True)
    if "--purge" in sys.argv[1:]:
        shutil.rmtree(data_dir(), ignore_errors=True)
        print("Uninstalled and purged handover files and event log.")
    else:
        print(f"Uninstalled. Handover files and event log kept in {data_dir()} (use --purge to remove).")


if __name__ == "__main__":
    main()
