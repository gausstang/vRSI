import argparse

from shinka.core import run_shinka_eval


def aggregate(results):
    value = float(results[0])
    return {"combined_score": max(0.0, min(value, 10.0)) / 10.0, "public": {"value": value}, "private": {}}


def validate(result):
    return (result != 3, None if result != 3 else "3 is declared invalid by this toy task")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--program_path")
    p.add_argument("--results_dir")
    a = p.parse_args()
    run_shinka_eval(program_path=a.program_path, results_dir=a.results_dir, experiment_fn_name="run_experiment",
                    num_runs=1, aggregate_metrics_fn=aggregate, validate_fn=validate)
