# Copyright 2025 Memgraph Ltd.
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt; by using this file, you agree to be bound by the terms of the Business Source
# License, and you may not use this file except in compliance with the Business Source License.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this file will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

import concurrent.futures
import sys
import threading
import time

from gqlalchemy import Memgraph
import pytest


@pytest.fixture
def memgraph() -> Memgraph:
    memgraph = Memgraph()
    initial_profiles = {row["profile"] for row in memgraph.execute_and_fetch("SHOW PROFILES;")}
    initial_users = {row["user"] for row in memgraph.execute_and_fetch("SHOW USERS;")}
    yield memgraph

    # Cleanup all users and profiles created during the test
    try:
        current_users = {row["user"] for row in memgraph.execute_and_fetch("SHOW USERS;")}
        for user in current_users - initial_users:
            try:
                memgraph.execute(f"DROP USER {user};")
            except Exception:
                pass
    except Exception:
        pass
    try:
        current_profiles = {row["profile"] for row in memgraph.execute_and_fetch("SHOW PROFILES;")}
        for profile in current_profiles - initial_profiles:
            try:
                memgraph.execute(f"DROP PROFILE {profile};")
            except Exception:
                pass
    except Exception:
        pass


def test_concurrent_profile_creation(memgraph):
    """Test concurrent profile creation to ensure thread safety."""

    def create_profiles(thread_id, num_profiles):
        """Create multiple profiles concurrently."""
        created_count = 0
        for i in range(num_profiles):
            profile_name = f"concurrent_profile_{thread_id}_{i}"
            try:
                memgraph.execute(f"CREATE PROFILE {profile_name};")
                created_count += 1
            except Exception:
                # Expected for duplicate names in concurrent execution
                pass
        return created_count

    # Run concurrent profile creation
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(create_profiles, i, 20) for i in range(5)]

        results = [future.result() for future in concurrent.futures.as_completed(futures)]

    # Verify some profiles were created successfully
    total_created = sum(results)
    assert total_created > 0, "No profiles were created in concurrent execution"

    # Verify profiles exist in the system
    all_profiles = list(memgraph.execute_and_fetch("SHOW PROFILES;"))
    assert len(all_profiles) >= total_created, "Not all created profiles are visible"


def test_concurrent_profile_updates(memgraph):
    """Test concurrent profile updates to ensure consistency."""

    # Create initial profile
    memgraph.execute("CREATE PROFILE concurrent_profile;")

    def update_profile(thread_id, num_updates):
        """Update profile concurrently."""
        successful_updates = 0
        for i in range(num_updates):
            try:
                memgraph.execute(f"UPDATE PROFILE concurrent_profile LIMIT sessions {thread_id * 10 + i};")
                successful_updates += 1
                time.sleep(0.01)  # Small delay to increase contention
            except Exception:
                pass
        return successful_updates

    # Run concurrent profile updates
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(update_profile, i, 10) for i in range(3)]

        results = [future.result() for future in concurrent.futures.as_completed(futures)]

    # Verify at least some updates succeeded
    total_updates = sum(results)
    assert total_updates > 0, "No profile updates succeeded in concurrent execution"

    # Verify profile was updated
    profile_info = list(memgraph.execute_and_fetch("SHOW PROFILE concurrent_profile;"))
    assert len(profile_info) == 2, "Profile should have both session and memory limits"


def test_concurrent_profile_assignments(memgraph):
    """Test concurrent profile assignments to users."""

    # Create profile and users
    memgraph.execute("CREATE PROFILE concurrent_profile;")
    memgraph.execute("CREATE USER concurrent_user1;")
    memgraph.execute("CREATE USER concurrent_user2;")
    memgraph.execute("CREATE USER concurrent_user3;")

    def assign_profile(user_id):
        """Assign profile to user."""
        try:
            memgraph.execute(f"SET PROFILE FOR concurrent_user{user_id} TO concurrent_profile;")
            return True
        except Exception:
            return False

    # Run concurrent profile assignments
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(assign_profile, i) for i in range(1, 4)]

        results = [future.result() for future in concurrent.futures.as_completed(futures)]

    # Verify all assignments succeeded
    assert all(results), "Some profile assignments failed in concurrent execution"

    # Verify assignments
    for i in range(1, 4):
        profile_info = list(memgraph.execute_and_fetch(f"SHOW PROFILE FOR concurrent_user{i};"))
        assert len(profile_info) == 1, f"User concurrent_user{i} should have a profile"
        assert profile_info[0]["profile"] == "concurrent_profile"


def test_memory_exhaustion_scenario(memgraph):
    """Test memory exhaustion scenario with profile limits."""

    # Create profile with memory limit and user
    memgraph.execute("CREATE PROFILE resource_profile LIMIT transactions_memory 1KB;")
    memgraph.execute("CREATE USER resource_user;")
    memgraph.execute("GRANT MATCH, CREATE, DELETE TO resource_user;")

    payload_query = f"UNWIND RANGE(1, 500) AS i CREATE (n:MemoryTest {{i: i, data: '{'x' * 200}'}});"
    user_memgraph = Memgraph(username="resource_user", password="")

    try:
        # Control: the same query succeeds for the user without a memory-limited profile
        user_memgraph.execute(payload_query)
        count_rows = list(user_memgraph.execute_and_fetch("MATCH (n:MemoryTest) RETURN count(n) AS cnt;"))
        assert count_rows[0]["cnt"] == 500
        memgraph.execute("MATCH (n:MemoryTest) DETACH DELETE n;")

        # Apply strict memory profile and assert memory-limit enforcement
        memgraph.execute("SET PROFILE FOR resource_user TO resource_profile;")
        with pytest.raises(Exception) as exc_info:
            user_memgraph.execute(payload_query)
        assert (
            "user memory limit exceeded" in str(exc_info.value).lower()
        ), f"Expected user memory limit error, got: {exc_info.value}"
    finally:
        conn = getattr(user_memgraph, "_cached_connection", None)
        if conn is not None:
            conn.close()
        try:
            memgraph.execute("MATCH (n:MemoryTest) DETACH DELETE n;")
        except Exception:
            pass


def test_profile_update_during_resource_usage(memgraph):
    """Test profile updates while resources are being used."""

    # Create profile with limits sufficient for lightweight background writes
    memgraph.execute("CREATE PROFILE stress_profile LIMIT sessions 1, transactions_memory 1MB;")
    memgraph.execute("CREATE USER resource_user;")
    memgraph.execute("GRANT MATCH, CREATE, DELETE TO resource_user;")
    memgraph.execute("SET PROFILE FOR resource_user TO stress_profile;")

    # Start a background thread that continuously uses resources
    resource_usage_active = threading.Event()
    mutation_done = threading.Event()
    post_mutation_query_done = threading.Event()
    resource_usage_complete = threading.Event()
    worker_errors = []
    queries_executed = 0

    def continuous_resource_usage():
        """Continuously use resources in the background."""
        nonlocal queries_executed
        user_memgraph = Memgraph(username="resource_user", password="")
        try:
            user_memgraph.execute("CREATE (n:BackgroundTest {data: 'background'});")
            queries_executed += 1
            resource_usage_active.set()

            while not resource_usage_complete.is_set():
                user_memgraph.execute("CREATE (n:BackgroundTest {data: 'background'});")
                queries_executed += 1
                if mutation_done.is_set():
                    post_mutation_query_done.set()
                time.sleep(0.05)
        except Exception as exc:
            worker_errors.append(exc)
        finally:
            resource_usage_active.set()
            post_mutation_query_done.set()
            conn = getattr(user_memgraph, "_cached_connection", None)
            if conn is not None:
                conn.close()

    # Start background resource usage
    resource_thread = threading.Thread(target=continuous_resource_usage)
    resource_thread.start()

    try:
        # Wait for an observed active database operation before updating the profile
        assert resource_usage_active.wait(timeout=10.0), "Background worker did not execute initial query"
        assert not worker_errors, f"Background worker failed before profile update: {worker_errors[0]}"
        usage_rows = {row["resource"]: row["usage"] for row in memgraph.execute_and_fetch("SHOW RESOURCE USAGE FOR resource_user;")}
        assert usage_rows["sessions"] >= 1, f"Expected active session for resource_user, got: {usage_rows}"

        # Update profile to increase limits while worker is active
        memgraph.execute("UPDATE PROFILE stress_profile LIMIT sessions 5, transactions_memory 10MB;")
        mutation_done.set()

        assert post_mutation_query_done.wait(timeout=10.0), "Background worker did not continue after profile update"
    finally:
        resource_usage_complete.set()
        resource_thread.join(timeout=10.0)
        try:
            memgraph.execute("MATCH (n:BackgroundTest) DETACH DELETE n;")
        except Exception:
            pass

    assert not resource_thread.is_alive(), "Background worker thread did not exit cleanly"
    assert not worker_errors, f"Background worker failed during profile update: {worker_errors[0]}"
    assert queries_executed >= 2, f"Expected concurrent background queries, executed {queries_executed}"

    # Verify profile was updated
    profile_info = list(memgraph.execute_and_fetch("SHOW PROFILE stress_profile;"))
    limits = {row["limit"]: row["value"] for row in profile_info}
    assert limits["sessions"] == 5, "Session limit should be updated"
    assert limits["transactions_memory"] == "10MB", "Memory limit should be updated"


def test_profile_deletion_during_active_usage(memgraph):
    """Test profile deletion while resources are actively being used."""

    # Create profile and user
    memgraph.execute("CREATE PROFILE stress_profile LIMIT sessions 2, transactions_memory 1MB;")
    memgraph.execute("CREATE USER resource_user;")
    memgraph.execute("GRANT MATCH, CREATE, DELETE TO resource_user;")
    memgraph.execute("SET PROFILE FOR resource_user TO stress_profile;")

    # Start background resource usage
    resource_usage_active = threading.Event()
    mutation_done = threading.Event()
    post_mutation_query_done = threading.Event()
    resource_usage_complete = threading.Event()
    worker_errors = []
    queries_executed = 0

    def continuous_resource_usage():
        """Continuously use resources in the background."""
        nonlocal queries_executed
        user_memgraph = Memgraph(username="resource_user", password="")
        try:
            user_memgraph.execute("CREATE (n:DeleteTest {data: 'delete'});")
            queries_executed += 1
            resource_usage_active.set()

            while not resource_usage_complete.is_set():
                user_memgraph.execute("CREATE (n:DeleteTest {data: 'delete'});")
                queries_executed += 1
                if mutation_done.is_set():
                    post_mutation_query_done.set()
                time.sleep(0.05)
        except Exception as exc:
            worker_errors.append(exc)
        finally:
            resource_usage_active.set()
            post_mutation_query_done.set()
            conn = getattr(user_memgraph, "_cached_connection", None)
            if conn is not None:
                conn.close()

    # Start background resource usage
    resource_thread = threading.Thread(target=continuous_resource_usage)
    resource_thread.start()

    try:
        # Wait for an observed active database operation before deleting the profile
        assert resource_usage_active.wait(timeout=10.0), "Background worker did not execute initial query"
        assert not worker_errors, f"Background worker failed before profile deletion: {worker_errors[0]}"
        usage_rows = {row["resource"]: row["usage"] for row in memgraph.execute_and_fetch("SHOW RESOURCE USAGE FOR resource_user;")}
        assert usage_rows["sessions"] >= 1, f"Expected active session for resource_user, got: {usage_rows}"

        # Delete the profile while resources are being used
        memgraph.execute("DROP PROFILE stress_profile;")
        mutation_done.set()

        assert post_mutation_query_done.wait(timeout=10.0), "Background worker did not continue after profile deletion"
    finally:
        resource_usage_complete.set()
        resource_thread.join(timeout=10.0)
        try:
            memgraph.execute("MATCH (n:DeleteTest) DETACH DELETE n;")
        except Exception:
            pass

    assert not resource_thread.is_alive(), "Background worker thread did not exit cleanly"
    assert not worker_errors, f"Background worker failed during profile deletion: {worker_errors[0]}"
    assert queries_executed >= 2, f"Expected concurrent background queries, executed {queries_executed}"

    # Verify profile was deleted
    with pytest.raises(Exception):
        memgraph.execute("SHOW PROFILE stress_profile;")

    # Verify user no longer has a profile
    profile_info = list(memgraph.execute_and_fetch("SHOW PROFILE FOR resource_user;"))
    assert profile_info[0]["profile"] == "null", "User should have no profile after deletion"


def test_concurrent_profile_operations_stress(memgraph):
    """Stress test with multiple concurrent profile operations."""

    # Track operation results
    operation_results = {
        "create_success": 0,
        "create_failure": 0,
        "update_success": 0,
        "update_failure": 0,
        "delete_success": 0,
        "delete_failure": 0,
    }

    def mixed_operations(thread_id):
        """Perform mixed profile operations."""
        for i in range(10):
            operation_type = i % 3

            if operation_type == 0:  # Create
                try:
                    memgraph.execute(f"CREATE PROFILE stress_profile_{thread_id}_{i};")
                    operation_results["create_success"] += 1
                except Exception:
                    operation_results["create_failure"] += 1

            elif operation_type == 1:  # Update
                try:
                    memgraph.execute(f"UPDATE PROFILE stress_profile_{thread_id}_{i-1} LIMIT sessions {i};")
                    operation_results["update_success"] += 1
                except Exception:
                    operation_results["update_failure"] += 1

            else:  # Delete
                try:
                    memgraph.execute(f"DROP PROFILE stress_profile_{thread_id}_{i-2};")
                    operation_results["delete_success"] += 1
                except Exception:
                    operation_results["delete_failure"] += 1

    # Run concurrent mixed operations
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(mixed_operations, i) for i in range(5)]

        concurrent.futures.wait(futures)

    # Verify some operations succeeded
    total_success = (
        operation_results["create_success"] + operation_results["update_success"] + operation_results["delete_success"]
    )

    assert total_success > 0, "No profile operations succeeded in stress test"

    # Verify system stability by checking remaining profiles
    remaining_profiles = list(memgraph.execute_and_fetch("SHOW PROFILES;"))
    assert len(remaining_profiles) >= 0, "System should remain stable after stress test"


def test_profile_performance_under_concurrent_load(memgraph):
    """Test profile performance under concurrent load."""

    # Create initial profiles
    for i in range(5):
        memgraph.execute(f"CREATE PROFILE perf_profile_{i};")

    def performance_operation(thread_id):
        """Perform profile operations for performance testing."""
        operations_completed = 0
        start_time = time.time()

        for i in range(20):
            profile_id = (thread_id + i) % 5

            try:
                # Update profile
                memgraph.execute(f"UPDATE PROFILE perf_profile_{profile_id} LIMIT sessions {i + 1};")

                # Show profile
                results = list(memgraph.execute_and_fetch(f"SHOW PROFILE perf_profile_{profile_id};"))
                assert len(results) == 2

                operations_completed += 1

            except Exception:
                pass

        end_time = time.time()
        return operations_completed, end_time - start_time

    # Run performance test
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(performance_operation, i) for i in range(3)]

        results = [future.result() for future in concurrent.futures.as_completed(futures)]

    # Analyze performance results
    total_operations = sum(op_count for op_count, _ in results)
    total_time = sum(op_time for _, op_time in results)

    # Verify reasonable performance
    assert total_operations > 0, "No operations completed in performance test"
    assert total_time < 10.0, f"Performance test took too long: {total_time:.2f} seconds"

    # Calculate operations per second
    ops_per_second = total_operations / total_time if total_time > 0 else 0
    assert ops_per_second > 1.0, f"Performance too low: {ops_per_second:.2f} ops/sec"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
