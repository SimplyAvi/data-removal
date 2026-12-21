"""Let the family.py launcher sit beside this package without hiding it.

Python prefers a family.py file over a family directory of the same name. The
launcher installs this finder before it imports the package, and the tests do
the same. Without it, `import family` would load the launcher and the commands
would be unreachable.
"""

import importlib.util
import sys
from pathlib import Path


class _PreferPackage:
    def __init__(self, root):
        self.root = Path(root)

    def find_spec(self, name, path, target=None):
        if name != 'family' or path is not None:
            return None
        init = self.root / 'family' / '__init__.py'
        if not init.is_file():
            return None
        return importlib.util.spec_from_file_location(
            'family', init, submodule_search_locations=[str(self.root / 'family')])


def install(root=None):
    root = Path(root) if root else Path(__file__).resolve().parent.parent
    if not any(isinstance(item, _PreferPackage) for item in sys.meta_path):
        sys.meta_path.insert(0, _PreferPackage(root))
    return root
