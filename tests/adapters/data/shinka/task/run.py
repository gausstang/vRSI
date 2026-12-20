from shinka.core import EvolutionConfig, ShinkaEvolveRunner
from shinka.database import DatabaseConfig
from shinka.launch import LocalJobConfig

evo = EvolutionConfig(init_program_path="initial.py", results_dir="results", num_generations=10,
                      patch_types=["diff"], patch_type_probs=[1.0],
                      llm_models=["local/stub@http://127.0.0.1:8766/v1"], llm_dynamic_selection=None,
                      embedding_model=None, meta_rec_interval=None, max_novelty_attempts=1)
runner = ShinkaEvolveRunner(evo_config=evo, job_config=LocalJobConfig(eval_program_path="evaluate.py"),
                            db_config=DatabaseConfig(num_islands=2, archive_size=5),
                            max_evaluation_jobs=1, max_proposal_jobs=1, max_db_workers=1)
runner.run()
