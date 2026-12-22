# Contributing

`exportproof/checks.py` finds and repairs, `exportproof/__init__.py` is the panel.

```bash
blender --background --factory-startup --python-exit-code 1 --python tests/run.py
blender --factory-startup --python tests/picture.py -- pictures
```

A new check needs a test in which it finds something, and one in which it must stay quiet. A repair must not move anything the user sees: compare the corners in world space before and after.
