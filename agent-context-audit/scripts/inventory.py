#!/usr/bin/env python3
"""List possible agent-facing files as JSON Lines, without reading their contents."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def paths(root, *args):
    return {os.fsdecode(p) for p in git(root, "ls-files", "-z", *args).split(b"\0") if p}


def kind(path, skill_dirs):
    p = PurePosixPath(path)
    name = p.name.casefold()
    parts = {v.casefold() for v in p.parts}
    if name == "skill.md":
        return "skill"
    if name in {"agents.md", "agents.override.md", "claude.md", "gemini.md",
                "copilot-instructions.md", "agents.local.md"}:
        return "instructions"
    if ("skills" in parts or any(parent in skill_dirs for parent in p.parents)):
        return "skill-resource"
    if (parts & {".cursorrules", ".cursor", ".codex", ".clinerules", ".windsurfrules",
                 ".windsurf", ".claude", ".agents", ".continue", ".roo", ".github"}
            or p.suffix.casefold() in {".mdc", ".rules"}):
        return "rule-or-config"
    if p.suffix.casefold() in {".md", ".mdx", ".markdown", ".mdown", ".rst", ".adoc", ".txt"}:
        return "document"
    return None


def inventory(repo, include_all=False):
    root = Path(os.fsdecode(git(repo, "rev-parse", "--show-toplevel").rstrip(b"\n")))
    tracked = paths(root, "--cached")
    files = tracked | paths(root, "--others", "--exclude-standard")
    skill_dirs = {PurePosixPath(f).parent for f in files
                  if PurePosixPath(f).name.casefold() == "skill.md"}
    for name in sorted(files):
        group = kind(name, skill_dirs)
        if not (include_all or group):
            continue
        path = root / name
        size = None
        try:
            if any((root / d).is_symlink() for d in PurePosixPath(name).parents):
                state = "symlink-parent"
            else:
                s = path.lstat()
                if stat.S_ISREG(s.st_mode):
                    size, state = s.st_size, "file"
                elif stat.S_ISLNK(s.st_mode):
                    state = "symlink"
                else:
                    state = "non-regular"
        except FileNotFoundError:
            state = "missing"
        except OSError:
            state = "unreadable"
        yield dict(path=name, bytes=size, kind=group or "other", state=state, tracked=name in tracked)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("repo", nargs="?", default=".")
    cli.add_argument("--all", action="store_true", help="include every non-ignored path and tracked file")
    opt = cli.parse_args()
    for entry in inventory(opt.repo, opt.all):
        print(json.dumps(entry, ensure_ascii=False))
