#!/usr/bin/env python3
"""
Rewrite the entire source code using the scripts found at
/odoo/upgrade_code

Each script is named {version}-{name}.py and exposes an upgrade function
that takes a single argument, the file_manager, and returns nothing.

The file_manager acts as a list of files, files have 3 attributes:
* path: the pathlib.Path where the file is on the file system;
* addon: the odoo addon in which the file is;
* content: the re-writtable content of the file (lazy).

There are additional utilities on the file_manager, such as:
* print_progress(current, total)

Example:

    def upgrade(file_manager):
        files = [f for f in file_manager if f.path.suffix == '.py']
        for fileno, file in enumerate(files, start=1):
            file.content = file.content.replace(..., ...)
            file_manager.print_progress(fileno, len(files))

The command line offers a way to select and run those scripts.

Please note that all the scripts are doing a best-effort a migrating the
source code, they only help do the heavy-lifting, they are not silver
bullets.
"""

import argparse
import functools
import importlib.util
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).parent.parent
UPGRADE = ROOT / 'upgrade_code'
AVAILABLE_EXT = ('.py', '.js', '.css', '.scss', '.xml', '.csv', '.po', '.pot')


try:
    import odoo.addons
    from . import Command
    from odoo import release
    from odoo.modules import initialize_sys_path
    from odoo.tools import config, parse_version
except ImportError:
    # Assume the script is directy executed (by opposition to be
    # executed via odoo-bin), happily release/parse_version are
    # standalone so we can hack our way there without importing odoo
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'tools'))
    import release
    from parse_version import parse_version
    # Avoid shadowing stdlib modules when running upgrade scripts, e.g. json with odoo/tools/json.py
    del sys.path[:2]
    class Command:
        """ Simplified version of the one in command.py, for standalone execution """
        def __init__(self):
            self.parser = argparse.ArgumentParser(
                prog=Path(sys.argv[0]).name,
                description=__doc__.replace('/odoo/upgrade_code', str(UPGRADE)),
                formatter_class=argparse.RawDescriptionHelpFormatter,
            )
    config = None
    initialize_sys_path = None


_UNSET = object()


class FileAccessor:
    addon: Path
    path: Path
    content: str | None

    def __init__(self, path: Path, addon_path: Path) -> None:
        self.path = path
        self.addon = addon_path / path.relative_to(addon_path).parts[0]
        self._content = _UNSET
        self.dirty = False

    @property
    def content(self):
        if self._content is _UNSET:
            try:
                self._content = self.path.read_text()
            except FileNotFoundError:
                self._content = None
            except Exception as e:
                e.add_note(f"File: {self.path}")
                raise
        return self._content

    @content.setter
    def content(self, value):
        if self.content != value:
            self._content = value
            self.dirty = True

    def _save(self):
        if self.dirty:
            if self._content is not None:
                self.path.write_text(self._content)
            else:
                self.path.unlink(missing_ok=True)


class FileManager:
    addons_path: list[str]
    glob: str

    def __init__(self, addons_path: list[str], glob: str = '**/*') -> None:
        self.addons_path = addons_path
        self.glob = glob
        self._modules = {
            addon.name: addon
            for addon_path in addons_path
            for addon in Path(addon_path).iterdir()
            if addon.is_dir() and (addon / '__manifest__.py').exists()
        }
        self._files = {
            str(path): FileAccessor(path, addon_path)
            for apath in addons_path
            if (addon_path := Path(apath))
            for path in addon_path.glob(glob)
            if path.suffix in AVAILABLE_EXT
            if (parts := path.parts)
            if '__pycache__' not in parts
            if '.git' not in parts
            if path.is_file()
        }
        self._added_files = set()
        self._summary = []

    def __iter__(self) -> Iterator[FileAccessor]:
        return (
            file for file in self._files.values()
            if file._content is not None
        )

    def __len__(self):
        return sum(1 for _ in self)

    def get_modules(self) -> list[str]:
        """ Return the list of all modules in the addons-path. """
        return list(self._modules)

    def get_file(self, module: str, file_name: str) -> FileAccessor:
        """ Return the given file. """
        try:
            addon = self._modules[module]
            path = addon / file_name

            file = self._files.get(str(path))
            if file is None:
                file_path = str(path)
                file = FileAccessor(path, addon.parent)
                if not path.is_file():
                    file._content = None
                self._files[file_path] = file
                self._added_files.add(file_path)
            return file

        except KeyError:
            raise ValueError(f"You may not access file {module}/{file_name}")

    def reset(self):
        """Reset changes in the file manager."""
        for file in self._added_files:
            self._files.pop(file)
        self._added_files.clear()
        for file in self._files.values():
            if file.dirty:
                file._content = _UNSET
                file.dirty = False

    def add_to_summary(self, message: str) -> None:
        if message:
            self._summary.append(message)

    if sys.stdout.isatty():
        def print_progress(self, current: int, total: int | None =None, file_name : str | Path = ""):
            total = total or len(self) or 1
            print(f'\033[K{current / total:>4.0%} \033[37m{file_name}\033[0m', end='\r', file=sys.stderr)  # noqa: T201

        def print_summary(self) -> None:
            if self._summary:
                print("\n" + "\n".join(self._summary))  # noqa: T201
    else:
        def print_progress(self, current: int, total: int | None =None, file_name : str | Path = ""):
            pass

        def print_summary(self) -> None:
            pass


def get_upgrade_code_scripts(from_version: tuple[int, ...], to_version: tuple[int, ...]) -> list[tuple[str, ModuleType]]:
    modules: list[tuple[str, ModuleType]] = []
    for script_path in sorted(UPGRADE.glob('*.py')):
        version = parse_version(script_path.name.partition('-')[0])
        if from_version <= version <= to_version:
            spec = importlib.util.spec_from_file_location(script_path.name, str(script_path))
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            modules.append((script_path.name, module))
    return modules


def migrate(
    addons_path: list[str] | FileManager,
    glob: str,
    from_version: tuple[int, ...] | None = None,
    to_version: tuple[int, ...] | None = None,
    script: str | None = None,
    dry_run: bool = False,
):
    if script:
        script_path = Path(script).absolute()
        if not script_path.is_file():
            candidate_paths = list(UPGRADE.glob(f'*{script.removesuffix(".py")}*.py'))
            if len(candidate_paths) == 1:
                script_path = candidate_paths[0]
            else:
                raise FileNotFoundError(script)
        script_path.relative_to(UPGRADE)  # safeguard, prevent going up
        spec = importlib.util.spec_from_file_location(script_path.name, str(script_path))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        modules = [(script_path.name, module)]
    else:
        modules = get_upgrade_code_scripts(from_version, to_version)

    if isinstance(addons_path, FileManager):
        file_manager = addons_path
        assert not glob, "FileManager given with a glob, unsupported"
    else:
        file_manager = FileManager(addons_path, glob)
    for (name, module) in modules:
        file_manager.print_progress(0)  # 0%
        module.upgrade(file_manager)
        file_manager.print_progress(len(file_manager))  # 100%

    dirty_files = [file for file in file_manager._files.values() if file.dirty]
    for file in sorted(dirty_files, key=lambda file: str(file.path)):
        status = 'deleted' if file.content is None else 'updated'
        print(f"{status}: {file.path}")  # noqa: T201
        if not dry_run:
            file._save()

    file_manager.print_summary()
    return bool(dirty_files)


class UpgradeCode(Command):
    """ Rewrite the entire source code using the scripts found at /odoo/upgrade_code """
    name = 'upgrade_code'

    def __init__(self):
        super().__init__()
        group = self.parser.add_mutually_exclusive_group(required=True)
        group.add_argument(
            '--script',
            metavar='NAME',
            help="run this single script")
        group.add_argument(
            '--from',
            dest='from_version',
            type=parse_version,
            metavar='VERSION',
            help="run all scripts starting from this version, inclusive")
        self.parser.add_argument(
            '--to',
            dest='to_version',
            type=parse_version,
            default=parse_version(release.version),
            metavar='VERSION',
            help=f"run all scripts until this version, inclusive (default: {release.version})")
        self.parser.add_argument(
            '--glob',
            default='**/*',
            help="select the files to rewrite (default: %(default)s)")
        self.parser.add_argument(
            '--dry-run',
            action='store_true',
            help="list the files that would be re-written, but rewrite none")
        self.parser.add_argument(
            '--addons-path',
            type=(
                functools.partial(config.parse, 'addons_path')
                if config else
                # the paths must be resolved already
                lambda addons_path: [p for p in addons_path.split(',') if p]
            ),
            default=config['addons_path'] if config else [],
            metavar='PATH,...',
            help="specify additional addons paths (separated by commas)",
        )

    def run(self, cmdargs):
        options = self.parser.parse_args(cmdargs)
        if initialize_sys_path:
            config['addons_path'] = options.addons_path
            initialize_sys_path()
            options.addons_path = odoo.addons.__path__
        if not options.addons_path:
            self.parser.error("--addons-path is required when used standalone")
        is_dirty = migrate(**vars(options))
        sys.exit(int(is_dirty))


if __name__ == '__main__':
    UpgradeCode().run(sys.argv[1:])
