"""
Dynamic tool discovery.

Every module in this package is imported automatically and
scanned for Tool instances defined at module level. Adding a
new tool only requires creating a new file in tools/ that
builds a Tool object; it does not need to be registered here.
"""

import importlib
import logging
import os
import pkgutil

from tools.tool import Tool

logger = logging.getLogger(__name__)

# Modules that are part of the tools package itself,
# not individual tools, so they are skipped.
_EXCLUDED_MODULE_NAMES = {
    "tool",
    "tools"
}


def discover_tools():
    """
    Imports every module in this package and collects all
    Tool instances found at module level.
    """

    discovered_tools = []

    package_directory = os.path.dirname(
        __file__
    )

    for module_info in pkgutil.iter_modules(
        [package_directory]
    ):
        module_name = module_info.name

        if module_name in _EXCLUDED_MODULE_NAMES:
            continue

        try:
            module = importlib.import_module(
                f"tools.{module_name}"
            )

        except Exception as error:
            logger.error(
                "Eroare la încărcarea modulului de tool "
                "'%s': %s: %s",
                module_name,
                type(error).__name__,
                error
            )
            continue

        for attribute_name in dir(module):
            attribute = getattr(
                module,
                attribute_name
            )

            if isinstance(attribute, Tool):
                discovered_tools.append(
                    attribute
                )

    return discovered_tools


tools = discover_tools()
