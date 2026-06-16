from extractor.runtime.config import runtime_validation as _impl

for _name, _value in vars(_impl).items():
    if not (_name.startswith("__") and _name.endswith("__")):
        globals()[_name] = _value

del _impl, _name, _value

