"""Everything public says what it is for, so the documentation can't fall behind."""
import importlib
import inspect
from pathlib import Path

SRC = Path(__file__).parent.parent / 'src'


def undocumented():
    """Modules, classes, functions and methods without a docstring. An override may lean on what it overrides, if that
    is documented or comes from Qt or Python."""
    for path in sorted(SRC.rglob('*.py')):
        name = '.'.join(path.relative_to(SRC).with_suffix('').parts).removesuffix('.__init__')
        module = importlib.import_module(name)
        if not module.__doc__:
            yield name
        for key, thing in vars(module).items():
            if key.startswith('_') or getattr(thing, '__module__', None) != name:
                continue
            if inspect.isfunction(thing) and not thing.__doc__:
                yield f"{name}.{key}"
            if inspect.isclass(thing):
                if not vars(thing).get('__doc__'):
                    yield f"{name}.{key}"
                yield from (f"{name}.{key}.{method}" for method in methods_without(thing))


def methods_without(cls):
    for name, member in vars(cls).items():
        function = getattr(member, 'fget', None) or getattr(member, '__func__', member)
        if name.startswith('_') or not inspect.isfunction(function) or function.__name__ == '<lambda>' or function.__doc__:
            continue
        above = next((vars(base)[name] for base in cls.__mro__[1:] if name in vars(base)), None)
        ours = getattr(getattr(above, 'fget', None) or getattr(above, '__func__', above), '__module__', None) in OUR_MODULES
        if above is None or (ours and not above.__doc__):
            yield name


OUR_MODULES = {'.'.join(p.relative_to(SRC).with_suffix('').parts).removesuffix('.__init__') for p in SRC.rglob('*.py')}


def test_everything_public_is_documented(qapp):
    assert list(undocumented()) == []
