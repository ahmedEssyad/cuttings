"""A test module that needs an optional extra which is not installed (the MCP server's: Python 3.10+) is
skipped, not an error: the commands' own tests still run on a base install."""
import re

import pytest

EXTRAS = ('mcp', 'PIL', 'cv2', 'numpy', 'trafilatura', 'yt_dlp')      # pip install cuttings


class ModuleWithExtras(pytest.Module):

    def collect(self):
        try:
            return list(super().collect())
        except self.CollectError as error:
            missing = re.search(r"No module named '(\w+)", str(error))
            if missing and missing.group(1) in EXTRAS:
                pytest.skip('needs %s (an optional extra, not installed)' % missing.group(1), allow_module_level=True)
            raise


def pytest_pycollect_makemodule(module_path, parent):
    return ModuleWithExtras.from_parent(parent, path=module_path)
