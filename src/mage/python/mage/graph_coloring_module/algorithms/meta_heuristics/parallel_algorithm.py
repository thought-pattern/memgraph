"""Utilities for parallel algorithm."""

from abc import ABC, abstractmethod
from logging import getLogger as logging_getLogger
from multiprocessing import (
    Manager as mp_Manager,
    Process as mp_Process,
    Value as mp_Value,
)
from multiprocessing.connection import wait as mp_connection_wait
from pickle import PicklingError

from mage.graph_coloring_module.algorithms.algorithm import Algorithm, no_host_abort
from mage.graph_coloring_module.components.chain_chunk import ChainChunk, split_chain_chunks
from mage.graph_coloring_module.components.individual import Individual
from mage.graph_coloring_module.components.population import Population
from mage.graph_coloring_module.exceptions import PopulationCreationException
from mage.graph_coloring_module.graph import Graph
from mage.graph_coloring_module.parameters import Parameter
from mage.graph_coloring_module.utils.parameters_utils import param_value
from mage.graph_coloring_module.utils.validation import validate

logger = logging_getLogger("graph_coloring")

# Error below which a coloring that also satisfies the coloring invariant counts as solved.
SOLUTION_ERROR_TOLERANCE = 1e-5
# How long the parent waits on worker exits before polling the host abort check again, i.e. the latency with which a
# host cancellation reaches the workers.
WORKER_ABORT_POLL_SECONDS = 0.1


class ParallelAlgorithm(Algorithm, ABC):
    """A class that represents an abstract parallel algorithm."""

    @validate(
        Parameter.NO_OF_PROCESSES,
        Parameter.POPULATION_SIZE,
        Parameter.NO_OF_COLORS,
        Parameter.INIT_ALGORITHMS,
        Parameter.ERROR,
    )
    def run(self, graph: Graph, parameters: dict, abort_check=no_host_abort) -> Individual:
        """Runs the algorithm in a given number of processes and returns the best individual.

        Parameters that must be specified:
        :no_of_processes: the number of processes to run an algorithm in
        :error: a function that defines an error

        The host abort check is polled while workers run; however the run ends (completion, host abort, interruption
        or failure), every started worker is stopped and reaped before the result or exception leaves.
        """

        no_of_processes = param_value(graph, parameters, Parameter.NO_OF_PROCESSES)
        population_size = param_value(graph, parameters, Parameter.POPULATION_SIZE)
        no_of_colors = param_value(graph, parameters, Parameter.NO_OF_COLORS)
        init_algorithms = param_value(graph, parameters, Parameter.INIT_ALGORITHMS)
        error = param_value(graph, parameters, Parameter.ERROR)
        if not isinstance(no_of_processes, int) or isinstance(no_of_processes, bool) or no_of_processes < 1:
            raise ValueError("no_of_processes must be a positive integer")
        if not isinstance(population_size, int) or isinstance(population_size, bool) or population_size < 1:
            raise ValueError("population_size must be a positive integer")
        if not isinstance(no_of_colors, int) or isinstance(no_of_colors, bool) or no_of_colors < 1:
            raise ValueError("no_of_colors must be a positive integer")
        if not isinstance(init_algorithms, list):
            raise TypeError("init_algorithms must be a list")
        individual_error = getattr(error, "individual_err", False)
        if not callable(individual_error):
            raise TypeError("error must provide individual_err()")

        def individual_error_value(error_graph: Graph, individual: Individual) -> float:
            value = individual_error(error_graph, individual, parameters)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError("error.individual_err() must return a number")
            numeric_value = float(value)
            return numeric_value

        individuals = []
        for algorithm in init_algorithms[:population_size]:
            run_algorithm = getattr(algorithm, "run", False)
            if not callable(run_algorithm):
                raise TypeError("every initialization algorithm must provide run()")
            individual = run_algorithm(graph, parameters, abort_check)
            if not isinstance(individual, Individual):
                raise PopulationCreationException("An initialization algorithm did not produce an Individual")
            individuals.append(individual)
        individuals.extend(Individual(no_of_colors, graph) for _ in range(population_size - len(individuals)))
        populations = split_chain_chunks(graph, individuals, no_of_processes)
        active_processes = len(populations)

        initial_best_solutions = {
            pid: population.best_individual(individual_error_value) for pid, population in enumerate(populations)
        }
        solved = [
            individual
            for population in populations
            for individual in population.individuals
            if self.is_solution(individual, individual_error_value(graph, individual))
        ]
        if solved:
            best_individual = min(solved, key=lambda individual: individual_error_value(graph, individual))
            return best_individual

        abort_check()
        try:
            manager_context = mp_Manager()
        except Exception as err:
            raise RuntimeError("Failed to create graph-coloring process coordination") from err

        worker_parameters = dict(parameters)
        worker_parameters[Parameter.NO_OF_PROCESSES] = active_processes

        with manager_context as manager:
            running_flag = mp_Value("i", 1)
            best_solutions = manager.dict(initial_best_solutions)
            last_individuals = manager.dict()
            first_individuals = manager.dict()

            for pid in range(active_processes):
                last_individuals[pid] = populations[pid][-1]
                first_individuals[pid] = populations[pid][0]

            processes = [
                mp_Process(
                    target=self.algorithm,
                    args=(
                        pid,
                        graph,
                        populations[pid],
                        best_solutions,
                        first_individuals,
                        last_individuals,
                        running_flag,
                        worker_parameters,
                    ),
                )
                for pid in range(active_processes)
            ]

            started_processes = []
            failed_processes = []
            try:
                for process in processes:
                    try:
                        process.start()
                    except (OSError, PicklingError, TypeError, AttributeError) as err:
                        raise RuntimeError("Failed to start every graph-coloring worker") from err
                    started_processes.append(process)
                self.wait_for_workers(started_processes, abort_check)
                failed_processes = [
                    process.pid for process in started_processes if process.exitcode not in (None, 0)
                ]
            finally:
                self.stop_workers(started_processes, running_flag)

            if not failed_processes:
                failed_processes = [process.pid for process in started_processes if process.exitcode != 0]
            if failed_processes:
                raise RuntimeError(f"Graph-coloring workers failed: {failed_processes}")

            # A valid coloring outranks any invalid one; ties and the invalid remainder are ordered by error.
            best_individual = min(
                best_solutions.values(),
                key=lambda individual: (
                    len(individual.conflict_nodes) > 0,
                    individual_error_value(graph, individual),
                ),
            )

            return best_individual

    def is_solution(self, individual: Individual, error_value: float) -> bool:
        """A solution meets the weighted objective (error within SOLUTION_ERROR_TOLERANCE) and the coloring invariant
        (no edge joins two nodes of one color, whatever its weight), so a zero-weight or fractional conflict is never
        reported as solved."""
        solved = abs(error_value) < SOLUTION_ERROR_TOLERANCE and not individual.conflict_nodes
        return solved

    def wait_for_workers(self, workers: list, abort_check) -> bool:
        """Waits until every worker has exited or any worker fails, polling the host abort check between waits so
        that a host cancellation raises here and a failed worker lets cleanup stop the remaining peers."""
        running = [worker for worker in workers if worker.is_alive()]
        while running:
            abort_check()
            if any(worker.exitcode not in (None, 0) for worker in workers):
                return False
            mp_connection_wait(
                [worker.sentinel for worker in running],
                timeout=WORKER_ABORT_POLL_SECONDS,
            )
            running = [worker for worker in running if worker.is_alive()]
            if any(worker.exitcode not in (None, 0) for worker in workers):
                return False
        return False

    def stop_workers(self, workers: list, running_flag=None) -> bool:
        """Stops and reaps every started worker. A worker still running at this point belongs to an abandoned run
        (host abort, interrupted wait, worker failure or startup failure): forced cleanup clears the shared flag
        without acquiring any worker-owned lock, terminates live workers directly, and joins every started worker."""
        if running_flag is not None:
            get_obj = getattr(running_flag, "get_obj", None)
            if callable(get_obj):
                get_obj().value = 0
            elif not callable(getattr(running_flag, "get_lock", None)):
                running_flag.value = 0
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
        for worker in workers:
            worker.join()
        return False

    @abstractmethod
    def algorithm(
        self,
        pid: int,
        graph: Graph,
        population: Population,
        best_solutions: dict[int, Individual],
        first_individuals: dict[int, Individual],
        last_individuals: dict[int, Individual],
        running_flag,
        parameters: dict,
    ) -> bool:
        """A function that executes an algorithm."""

    def previous_pid(self, pid: int, no_of_processes: int):
        prev_pid = pid - 1 if pid > 0 else no_of_processes - 1
        return prev_pid

    def internal_next_pid(self, pid: int, no_of_processes: int):
        next_pid = pid + 1 if pid + 1 < no_of_processes else 0
        return next_pid
