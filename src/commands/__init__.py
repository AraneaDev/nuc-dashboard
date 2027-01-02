"""
Everything the dashboard can be told to do in words. The command line and the chat use these.

Commands run in the dashboard itself, on the thread of the screen, so a change shows at once. Each has a level:
'read' looks, 'change' alters the look or the settings and can be undone, 'act' does something to the server.
An agent in the chat needs a person's yes for the last kind; see Commands.needs_yes().
"""

from .core import Commands

__all__ = ['Commands']
