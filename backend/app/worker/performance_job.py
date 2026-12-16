"""Entrypoint for a single persisted Kubernetes performance shard."""

import sys

from app.worker.tasks_performance import run_performance_test


if __name__ == "__main__":
    run_performance_test.run(int(sys.argv[1]))
