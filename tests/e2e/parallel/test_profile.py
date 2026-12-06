# Copyright 2025 Memgraph Ltd.
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt; by using this file, you agree to be bound by the terms of the Business Source
# License, and you may not use this file except in compliance with the Business Source License.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

"""
Tests for PROFILE output of parallel queries.

PROFILE output structure:
    - OPERATOR: operator name (e.g., "* ScanAll", "P ScanAll" for parallel)
    - ACTUAL HITS: number of rows/records processed (aggregated across parallel branches)
    - RELATIVE TIME %: percentage of total CPU cycles
    - ABSOLUTE TIME: CPU time in milliseconds

Parallel profiling behavior:
    - Each parallel branch collects its own ProfilingStats
    - Stats are merged after parallel execution:
        - actual_hits: summed across all branches
        - num_cycles: summed across all branches (used for timing)
        - profile_execution_time: summed across all branches
    - This means parallel operators show TOTAL work done, not wall-clock time
"""

import multiprocessing
import re
import sys
import time
from typing import Optional

from common import clear_database, pq, setup_thread_count_db
from neo4j import GraphDatabase
import pytest


class TestParallelProfile:
    """
    Tests for PROFILE output of parallel queries.
    Verifies that profiling information is correctly collected and reported
    for parallel operators.
    """

    @pytest.fixture(autouse=True)
    def setup(self, memgraph):
        self.memgraph = memgraph
        clear_database(memgraph)
        # Create test data
        memgraph.execute_query(
            """
            UNWIND range(1, 100) AS i
            CREATE (:Node {id: i, value: i % 10, category: CASE WHEN i % 3 = 0 THEN 'A' ELSE 'B' END})
            """
        )

    def _get_profile_plan(self, query):
        """Helper to get the profile plan content."""
        result = self.memgraph.fetch_all(f"PROFILE {query}")
        return result

    def _verify_operator_in_profile(self, profile_results, operator_substring):
        """Check if an operator appears in the profile output."""
        for record in profile_results:
            operator = record.get("OPERATOR", "")
            if operator_substring in operator:
                return True
        return False

    def _get_operator_hits(self, profile_results, operator_substring):
        """Get the ACTUAL HITS for a specific operator."""
        for record in profile_results:
            operator = record.get("OPERATOR", "")
            if operator_substring in operator:
                return record.get("ACTUAL HITS", 0)
        return None

    def _get_operator_absolute_time(self, profile_results, operator_substring):
        """
        Get the ABSOLUTE TIME for a specific operator.
        Returns the time in milliseconds as a float, or None if not found.
        """
        for record in profile_results:
            operator = record.get("OPERATOR", "")
            if operator_substring in operator:
                abs_time_str = record.get("ABSOLUTE TIME", "")
                if abs_time_str:
                    # Parse "  0.123456 ms" format
                    match = re.search(r"([\d.]+)\s*ms", abs_time_str)
                    if match:
                        return float(match.group(1))
        return None

    def _get_operator_relative_time(self, profile_results, operator_substring):
        """
        Get the RELATIVE TIME % for a specific operator.
        Returns the percentage as a float, or None if not found.
        """
        for record in profile_results:
            operator = record.get("OPERATOR", "")
            if operator_substring in operator or operator_substring == "":
                # Try both "RELATIVE TIME %" and "RELATIVE TIME" keys
                rel_time_str = record.get("RELATIVE TIME %", "") or record.get("RELATIVE TIME", "")
                if rel_time_str:
                    # Parse "  10.123456 %" format
                    match = re.search(r"([\d.]+)\s*%", rel_time_str)
                    if match:
                        return float(match.group(1))
        return None

    def _get_scan_operator_name(self, profile_results):
        """
        Find the scan operator name in the profile.
        Parallel execution uses ScanParallel/ScanChunk, serial uses ScanAll.
        """
        for record in profile_results:
            operator = record.get("OPERATOR", "")
            if "ScanParallel" in operator or "ScanChunk" in operator:
                return "ScanChunk"  # Use ScanChunk for hit counting in parallel
            if "ScanAll" in operator:
                return "ScanAll"
        return "ScanAll"  # Default

    # =========================================================================
    # Basic Profile Tests
    # =========================================================================


class TestParallelProfileMatrix:
    """Consolidated profile tests for various dataset sizes and operators."""

    @pytest.mark.parametrize("n_elements", [100, 1000])
    def test_profile_basic_operators(self, memgraph, n_elements):
        """Verify profiling stats for basic operators across different dataset sizes."""
        clear_database(memgraph)
        memgraph.execute_query(f"UNWIND range(1, {n_elements}) AS i CREATE (:Node {{id: i, val: i % 10}})")

        for op_type, expect_parallel in [
            ("count(n)", True),
            ("n.val", False),
            ("n.id ORDER BY n.id", True),
        ]:
            query = pq(f"MATCH (n:Node) RETURN {op_type}")
            profile = memgraph.fetch_all(f"PROFILE {query}")

            # Verify scan operator and hits
            if expect_parallel:
                assert any("ScanChunk" in r["OPERATOR"] for r in profile), (
                    f"Expected parallel ScanChunk operator in profile for {query}: {profile}"
                )
                scan_op = "ScanChunk"
            else:
                scan_op = "ScanAll"
            hits = 0
            for r in profile:
                if scan_op in r["OPERATOR"]:
                    hits = r.get("ACTUAL HITS", 0)
                    break
            assert n_elements <= hits <= n_elements + 10, f"Expected ~{n_elements} hits, got {hits}"

            # Verify CPU time is reported
            has_time = any(
                r.get("ABSOLUTE TIME") and "ms" in r.get("ABSOLUTE TIME")
                for r in profile
                if not r["OPERATOR"].startswith("|")
            )
            assert has_time, f"Missing CPU time for query: {query}"


class TestParallelIndexSkip:
    """
    A scan over a string predicate reads the index with a predicate attached, which lets it
    leave whole runs of equal values behind instead of handing them up to the filter. Asking
    for parallelism must not give that up: the rows a scan produces are what the work above it
    costs, and PROFILE reports them per operator.
    """

    @pytest.fixture(autouse=True)
    def setup(self, memgraph):
        self.memgraph = memgraph
        clear_database(memgraph)
        # Few distinct values over many rows, so most of the column is runs of equal values and
        # skipping one is worth something.
        memgraph.execute_query("UNWIND range(1, 20000) AS i CREATE (:Skip {s: 'val-' + toString(i % 200)})")
        memgraph.execute_query("CREATE INDEX ON :Skip(s)")
        yield
        clear_database(memgraph)

    def _scan_hits(self, query, expect_parallel: bool = False):
        """The rows the expected scan operator handed upwards."""
        profile = self.memgraph.fetch_all(f"PROFILE {query}")
        expected_op = "ScanChunk" if expect_parallel else "ScanAllByLabelProperties"
        for record in profile:
            operator = record.get("OPERATOR", "")
            if expected_op in operator:
                return record.get("ACTUAL HITS", 0)
        raise AssertionError(f"expected {expected_op} operator in profile for {query}: {profile}")

    def test_a_contains_scan_skips_the_same_rows_however_it_is_planned(self):
        match = "MATCH (n:Skip) WHERE n.s CONTAINS 'val-7' RETURN count(n) AS c"

        serial_hits = self._scan_hits(match, expect_parallel=False)
        parallel_hits = self._scan_hits(pq(match), expect_parallel=True)

        # Non-vacuous: the predicate has to be leaving most of the column behind in the serial
        # plan, or the two numbers would agree for want of anything to skip.
        assert serial_hits < 5000, f"serial scan handed up {serial_hits} of 20000, so nothing was skipped"

        assert parallel_hits <= 2 * serial_hits, (
            f"the parallel scan handed up {parallel_hits} rows where the serial scan handed up "
            f"{serial_hits}, so it read the whole column instead of skipping"
        )

    def test_a_contains_scan_answers_the_same_however_it_is_planned(self):
        match = "MATCH (n:Skip) WHERE n.s CONTAINS 'val-7' RETURN count(n) AS c"

        serial = self.memgraph.fetch_all(match)[0]["c"]
        parallel = self.memgraph.fetch_all(pq(match))[0]["c"]

        assert serial == parallel
        assert serial == 1100


class TestParallelProfileWarmup:
    """
    Test profiling behavior across multiple runs to detect warm-up effects.

    On first run, thread pool workers may be cold/sleeping, causing the main thread
    to steal all work. This can result in disproportionate time in one operator.
    Subsequent runs with warm workers should show more consistent stats.
    """

    @pytest.fixture(autouse=True)
    def setup(self, memgraph):
        self.memgraph = memgraph
        clear_database(memgraph)
        yield
        clear_database(memgraph)

    def _get_profile_plan(self, query):
        """Helper to get the profile plan content."""
        result = self.memgraph.fetch_all(f"PROFILE {query}")
        return result

    def _get_operator_absolute_time(self, profile, operator_name):
        """Extract absolute time for an operator from profile output."""
        for row in profile:
            if operator_name in str(row):
                row_str = str(row)
                time_match = re.search(r"(\d+(?:\.\d+)?)\s*(us|ms|s|ns)", row_str)
                if time_match:
                    value = float(time_match.group(1))
                    unit = time_match.group(2)
                    if unit == "ns":
                        return value / 1_000_000
                    elif unit == "us":
                        return value / 1000
                    elif unit == "ms":
                        return value
                    elif unit == "s":
                        return value * 1000
        return None

    def _get_operator_relative_time(self, profile, operator_name):
        """Extract relative time percentage for an operator."""
        for row in profile:
            if operator_name in str(row):
                row_str = str(row)
                pct_match = re.search(r"(\d+(?:\.\d+)?)\s*%", row_str)
                if pct_match:
                    return float(pct_match.group(1))
        return None

    def test_profile_multiple_runs_cpu_time_consistency(self):
        """
        Test that CPU time is relatively consistent across multiple warm runs.

        First run may include thread pool initialization overhead.
        Subsequent runs should report similar CPU times.
        """
        # Create enough data that a warm scan takes several ms of CPU. A small scan is sub-millisecond,
        # and its run-to-run CPU time is dominated by scheduler/cache noise on shared CI runners -- the
        # max/min ratio below is only a real signal once the absolute time clears NOISE_FLOOR_MS.
        self.memgraph.execute_query("UNWIND range(1, 50000) AS i CREATE (:ConsistNode {id: i})")

        query = pq("MATCH (n:ConsistNode) RETURN n.id ORDER BY n.id")

        # Run multiple times
        cpu_times = []
        for _ in range(4):
            profile = self._get_profile_plan(query)
            # Try parallel operator first, then serial
            cpu_time = self._get_operator_absolute_time(profile, "ScanChunk")
            if cpu_time is None:
                cpu_time = self._get_operator_absolute_time(profile, "Scan")
            if cpu_time is not None:
                cpu_times.append(cpu_time)

        # Check that warm runs (after first) are consistent
        if len(cpu_times) >= 3:
            warm_times = cpu_times[1:]  # Skip first run

            # Warm runs should all be non-zero
            for i, t in enumerate(warm_times):
                assert t >= 0, f"Warm run {i+2} has invalid CPU time {t}"

            # Warm runs should be within 10x of each other (conservative). Enforce this only once the
            # measured CPU time is large enough to be meaningful: below NOISE_FLOOR_MS the reading is
            # noise-dominated and the ratio is not a real signal (it flaked here at ratios ~10-12).
            NOISE_FLOOR_MS = 3.0
            if all(t >= NOISE_FLOOR_MS for t in warm_times):
                max_ratio = max(warm_times) / min(warm_times)
                assert max_ratio < 10, f"Warm run CPU times vary too much: {warm_times}, ratio={max_ratio:.2f}"

    def test_profile_first_vs_subsequent_runs(self):
        """
        Document the warm-up effect: first run may differ from subsequent runs.

        This test doesn't assert specific behavior but logs the difference
        for visibility. The key insight is that after the first run,
        subsequent runs should be more similar to each other.
        """
        # Create test data
        self.memgraph.execute_query("UNWIND range(1, 200) AS i CREATE (:DiffNode {id: i, group: i % 5})")

        # Force a new parallel context by using a different query each time
        base_query = "MATCH (n:DiffNode) WHERE n.group = {} RETURN count(n)"

        profiles_per_group = {}
        for group in range(3):
            query = pq(base_query.format(group))
            profiles = []
            for _ in range(3):
                profile = self._get_profile_plan(query)
                profiles.append(profile)
            profiles_per_group[group] = profiles

        # For each group, subsequent runs should be more similar
        for group, profiles in profiles_per_group.items():
            times = []
            for profile in profiles:
                # Try parallel operator first, then serial
                cpu_time = self._get_operator_absolute_time(profile, "ScanChunk")
                if cpu_time is None:
                    cpu_time = self._get_operator_absolute_time(profile, "Scan")
                if cpu_time is not None:
                    times.append(cpu_time)

            # Just verify we got valid profiles (timing may vary)
            assert len(profiles) == 3, f"Group {group}: expected 3 profiles"
            # Times may be empty if operator names don't match - that's ok
            # as long as profiles were returned


# =============================================================================
# Helper functions for concurrent query tests
# =============================================================================


def run_query_in_process(
    uri: str,
    query: str,
    result_queue: multiprocessing.Queue,
    duration_hint: float = 5.0,
    stop_event=None,
    ready_event=None,
):
    """
    Execute a query in a separate process.
    When stop_event is provided, repeats execution until stop_event is set so
    background load provably overlaps foreground execution.
    """
    driver = None
    try:
        driver = GraphDatabase.driver(uri)
        iterations = 0
        last_count = 0
        with driver.session() as session:
            while True:
                result = session.run(query)
                records = list(result)
                last_count = len(records)
                iterations += 1
                if ready_event is not None and not ready_event.is_set():
                    ready_event.set()
                if stop_event is None or stop_event.is_set():
                    break
        result_queue.put(("success", last_count, iterations))
    except Exception as e:
        result_queue.put(("error", type(e).__name__, str(e)))
    finally:
        if ready_event is not None and not ready_event.is_set():
            ready_event.set()
        if driver is not None:
            driver.close()


def start_query_process(uri: str, query: str, continuous: bool = False) -> tuple:
    """
    Start a query in a separate process.
    Returns (process, result_queue) when continuous is False, or
    (process, result_queue, stop_event, ready_event) when continuous is True.
    """
    result_queue = multiprocessing.Queue()
    if continuous:
        stop_event = multiprocessing.Event()
        ready_event = multiprocessing.Event()
        process = multiprocessing.Process(
            target=run_query_in_process, args=(uri, query, result_queue, 5.0, stop_event, ready_event)
        )
        process.start()
        return process, result_queue, stop_event, ready_event

    process = multiprocessing.Process(target=run_query_in_process, args=(uri, query, result_queue))
    process.start()
    return process, result_queue


class TestParallelProfileConcurrent:
    """
    Tests for PROFILE output when worker threads are partially occupied.

    These tests simulate scenarios where:
    1. Some workers are busy with other queries
    2. The thread pool has limited availability
    3. Work distribution is affected by concurrent load
    """

    @pytest.fixture(autouse=True)
    def setup(self, memgraph):
        self.memgraph = memgraph
        self.uri = "bolt://localhost:7687"  # Default port
        clear_database(memgraph)
        # Create test data - moderate size for quick but measurable queries
        memgraph.execute_query(
            """
            UNWIND range(1, 1000) AS i
            CREATE (:ConcurrentNode {id: i, value: i % 100, group: i % 10})
            """
        )
        yield
        clear_database(memgraph)

    def _get_profile_plan(self, query):
        """Helper to get the profile plan content."""
        return self.memgraph.fetch_all(f"PROFILE {query}")

    def _get_operator_absolute_time(self, profile, operator_name):
        """Extract absolute time for an operator from profile output."""
        for row in profile:
            if operator_name in str(row):
                row_str = str(row)
                time_match = re.search(r"(\d+(?:\.\d+)?)\s*(us|ms|s|ns)", row_str)
                if time_match:
                    value = float(time_match.group(1))
                    unit = time_match.group(2)
                    if unit == "ns":
                        return value / 1_000_000
                    elif unit == "us":
                        return value / 1000
                    elif unit == "ms":
                        return value
                    elif unit == "s":
                        return value * 1000
        return None

    def _get_operator_hits(self, profile, operator_name):
        """Extract actual hits for an operator from profile output."""
        for row in profile:
            row_str = str(row)
            if operator_name in row_str:
                # Look for hits value - typically a number in the row
                # Profile format: OPERATOR | ACTUAL HITS | RELATIVE TIME | ABSOLUTE TIME
                parts = row_str.split("|") if "|" in row_str else row_str.split(",")
                for part in parts:
                    part = part.strip()
                    if part.isdigit():
                        return int(part)
        return None

    def _wait_for_workers_active(self, workers, timeout: float = 15.0):
        """Wait until every background worker has executed at least one query and remains active."""
        for proc, queue, _stop_event, ready_event in workers:
            assert ready_event.wait(timeout=timeout), "Background query worker did not start within timeout"
            if not queue.empty():
                outcome = queue.get_nowait()
                pytest.fail(f"Background query worker exited early: {outcome}")
            assert proc.is_alive(), "Background query worker is not alive before profiling started"

    def _stop_and_verify_workers(self, workers, timeout: float = 15.0):
        """Verify workers remained active across profiling, stop them, and assert all succeeded."""
        for proc, queue, _stop_event, _ready_event in workers:
            if not proc.is_alive():
                outcome = queue.get(timeout=1.0) if not queue.empty() else None
                pytest.fail(f"Background query worker exited before profiling finished: {outcome}")

        for _proc, _queue, stop_event, _ready_event in workers:
            stop_event.set()

        for proc, queue, _stop_event, _ready_event in workers:
            proc.join(timeout=timeout)
            assert not proc.is_alive(), "Background query worker did not stop cleanly"
            outcome = queue.get(timeout=5.0)
            assert outcome[0] == "success", f"Background query worker failed: {outcome}"
            assert outcome[2] >= 1, f"Background query worker did not execute any queries: {outcome}"

    def _cleanup_workers(self, workers):
        """Ensure all background workers are stopped even on test failure."""
        for _proc, _queue, stop_event, _ready_event in workers:
            stop_event.set()
        for proc, _queue, _stop_event, _ready_event in workers:
            if proc.is_alive():
                proc.join(timeout=2.0)
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=2.0)

    def test_profile_with_concurrent_queries(self):
        """
        Test profiling when multiple parallel queries run concurrently.

        This simulates a scenario where the thread pool has multiple queries
        competing for worker threads.
        """
        # Start a concurrent query that will run in parallel
        concurrent_query = pq("MATCH (n:ConcurrentNode) WHERE n.value > 50 RETURN count(n)")

        # Start multiple concurrent processes
        workers = []
        try:
            for _ in range(2):
                workers.append(start_query_process(self.uri, concurrent_query, continuous=True))

            self._wait_for_workers_active(workers)

            # Run our profiled query while others are running
            profile_query = pq("MATCH (n:ConcurrentNode) RETURN n.group, count(n) AS cnt")
            profile = self._get_profile_plan(profile_query)

            self._stop_and_verify_workers(workers)
        finally:
            self._cleanup_workers(workers)

        # Verify profiling still works - we should get valid stats
        # even when workers are busy
        assert profile is not None, "Profile should return results"
        assert len(profile) > 0, "Profile should have operator rows"

        # Check that we have a parallel scan operator
        has_scan = any("ScanChunk" in str(row) for row in profile)
        assert has_scan, f"Profile should include a parallel ScanChunk operator. Profile: {profile}"

    def test_profile_under_load_consistency(self):
        """
        Test that profiling results remain valid under concurrent load.

        Run the same query multiple times while other queries are executing
        and verify that results are consistent and valid.
        """
        # Create additional load data
        self.memgraph.execute_query(
            """
            UNWIND range(1, 500) AS i
            CREATE (:LoadNode {id: i, data: 'x' * (i % 50)})
            """
        )

        # Query we'll profile
        profile_query = pq("MATCH (n:ConcurrentNode) WHERE n.id < 500 RETURN count(n)")

        # Start background load
        load_query = pq("MATCH (n:LoadNode) RETURN n.id, n.data ORDER BY n.id")
        workers = []
        try:
            for _ in range(3):
                workers.append(start_query_process(self.uri, load_query, continuous=True))

            self._wait_for_workers_active(workers)

            # Run profiled query multiple times under load
            profiles = []
            for _ in range(3):
                profile = self._get_profile_plan(profile_query)
                profiles.append(profile)

            self._stop_and_verify_workers(workers)
        finally:
            self._cleanup_workers(workers)

        # All profiles should be valid
        for i, profile in enumerate(profiles):
            assert profile is not None, f"Profile {i} should not be None"
            assert len(profile) > 0, f"Profile {i} should have rows"

    def test_profile_serial_vs_parallel_under_load(self):
        """
        Compare serial and parallel profiling results under concurrent load.

        Even under load, serial and parallel execution should report
        similar total work done (actual hits should match).
        """
        base_query = "MATCH (n:ConcurrentNode) WHERE n.group = 5 RETURN count(n)"

        # Start some background load
        load_query = pq("MATCH (n:ConcurrentNode) RETURN n ORDER BY n.id LIMIT 500")
        workers = []
        try:
            workers.append(start_query_process(self.uri, load_query, continuous=True))
            self._wait_for_workers_active(workers)

            # Get serial profile
            serial_profile = self._get_profile_plan(base_query)

            # Get parallel profile
            parallel_profile = self._get_profile_plan(pq(base_query))

            self._stop_and_verify_workers(workers)
        finally:
            self._cleanup_workers(workers)

        # Both should have valid profiles
        assert serial_profile is not None
        assert parallel_profile is not None

        # Find Aggregate hits (count operation)
        serial_has_agg = any("Aggregate" in str(row) for row in serial_profile)
        parallel_has_agg = any("Aggregate" in str(row) for row in parallel_profile)

        assert serial_has_agg, "Serial profile should have Aggregate"
        assert parallel_has_agg, "Parallel profile should have Aggregate"
        assert any("ScanChunk" in str(row) for row in parallel_profile), (
            f"Parallel profile should include ScanChunk: {parallel_profile}"
        )

    def test_profile_heavy_concurrent_load(self):
        """
        Test profiling under heavy concurrent load (many parallel queries).

        This pushes the thread pool to its limits and verifies profiling
        still produces valid results.
        """
        # Create more data for heavier queries
        self.memgraph.execute_query(
            """
            UNWIND range(1, 2000) AS i
            CREATE (:HeavyNode {id: i, value: i * 2})
            """
        )

        # Heavy query to occupy workers
        heavy_query = pq("MATCH (n:HeavyNode) RETURN n.id, n.value ORDER BY n.value DESC LIMIT 1000")

        # Start multiple heavy queries
        workers = []
        try:
            for _ in range(4):  # Start 4 heavy queries
                workers.append(start_query_process(self.uri, heavy_query, continuous=True))

            self._wait_for_workers_active(workers)

            # Run profiled query - workers should be mostly occupied
            profile_query = pq("MATCH (n:ConcurrentNode) RETURN sum(n.value)")
            profile = self._get_profile_plan(profile_query)

            self._stop_and_verify_workers(workers)
        finally:
            self._cleanup_workers(workers)

        # Profile should still work
        assert profile is not None, "Profile should work under heavy load"

        # Should have Aggregate operator
        has_aggregate = any("Aggregate" in str(row) for row in profile)
        assert has_aggregate, "Profile should include Aggregate operator"

        # CPU time should be present
        cpu_time = self._get_operator_absolute_time(profile, "Aggregate")
        # Even under load, we should get timing information
        assert cpu_time is None or cpu_time >= 0, "CPU time should be valid if present"

    def test_profile_staggered_concurrent_queries(self):
        """
        Test profiling with staggered concurrent query starts.

        Start queries at different times to create varying levels of
        worker availability.
        """
        results = []
        workers = []

        # Stagger start of background queries
        bg_query = pq("MATCH (n:ConcurrentNode) RETURN n ORDER BY n.id")

        try:
            for delay in [0, 0.02, 0.04]:
                time.sleep(delay)
                worker = start_query_process(self.uri, bg_query, continuous=True)
                workers.append(worker)
                self._wait_for_workers_active([worker])

                # Profile while background queries are active
                profile_query = pq("MATCH (n:ConcurrentNode) WHERE n.group = 3 RETURN count(n)")
                profile = self._get_profile_plan(profile_query)
                results.append(profile)

            self._stop_and_verify_workers(workers)
        finally:
            self._cleanup_workers(workers)

        # All profiles should be valid
        for i, profile in enumerate(results):
            assert profile is not None, f"Staggered profile {i} should not be None"
            assert len(profile) > 0, f"Staggered profile {i} should have data"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA", "-v"]))
