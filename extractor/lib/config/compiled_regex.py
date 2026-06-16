from extractor.runtime.config import compiled_regex as _impl

for _name, _value in vars(_impl).items():
    if not (_name.startswith("__") and _name.endswith("__")):
        globals()[_name] = _value

del _impl, _name, _value

