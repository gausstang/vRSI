import importlib.util


def evaluate(program_path):
    spec = importlib.util.spec_from_file_location("candidate", program_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    value = module.f()
    return {"combined_score": max(0.0, min(float(value), 10.0)) / 10.0, "value": float(value)}
