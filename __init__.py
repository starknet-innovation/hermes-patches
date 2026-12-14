"""hermes-patches: every workaround we carry for Hermes, one module per fix, named after
the provider it is for.

Each fix registers its own middleware, acts only on requests to its provider, and can be
removed alone once its problem is fixed upstream. Nothing here changes Hermes's code.
"""
from . import venice_sealed_reasoning, venice_tool_images


def register(ctx):
    venice_sealed_reasoning.register(ctx)
    venice_tool_images.register(ctx)
