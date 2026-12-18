"""hermes-venice-fixes: every workaround we carry between Hermes and Venice, one module
per fix.

Each fix registers its own middleware, acts only on requests to Venice, and can be
removed alone once its problem is fixed upstream. Nothing here changes Hermes's code.
"""
from . import venice_sealed_reasoning, venice_tool_images


def register(ctx):
    venice_sealed_reasoning.register(ctx)
    venice_tool_images.register(ctx)
