from contextlib import contextmanager
import logging
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import time


def is_port_free(port: int, host: str = "127.0.0.1") -> bool:
    """Check if a TCP port on the given host is free (not in use)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.01)
        result = sock.connect_ex((host, port))
        return result != 0  # If connect_ex returns 0, port is in use


def wait_for_server(
    proc: subprocess.Popen, port: int, host: str = "127.0.0.1", delay: float = 0.1, timeout: float = 120.0
):
    """Wait until server is accepting TCP connections on the given port, while the process is alive.

    The deadline is generous because a server that has failed is recognised by
    exiting rather than by running out of time: the check below ends the wait
    the moment it does. What is left for the deadline to catch is a server that
    is alive and has stopped making progress, and a recovery on a loaded
    machine takes long enough that a tight one refuses that too.
    """
    start_time = time.time()

    while True:
        # If the server has exited early, fail fast
        if proc.poll() is not None:
            raise RuntimeError("Process exited before accepting connections.")

        try:
            with socket.create_connection((host, port), timeout=1):
                time.sleep(delay)
                return
        except OSError:
            if time.time() - start_time > timeout:
                raise TimeoutError(f"Server did not start on port {port} within {timeout} seconds.")
            time.sleep(0.01)


@contextmanager
def memgraph_server(memgraph, data_dir: Path, port, logger, extra_args=None, timeout=10, start_timeout=120.0):
    """Context manager for managing the Memgraph server lifecycle."""

    if not is_port_free(port):
        raise RuntimeError(f"Port {port} is already in use. Cannot start memgraph server.")

    memgraph_cmd = [
        str(memgraph),
        "--storage-properties-on-edges",
        "--log-level=TRACE",
        "--also-log-to-stderr",
        f"--bolt-port={port}",
        f"--data-directory={data_dir.resolve()}",
        "--metrics-format=OpenMetrics",
    ] + (extra_args if extra_args else [])

    logger.info("Starting Memgraph server...")
    stdout_file = tempfile.TemporaryFile()
    stderr_file = tempfile.TemporaryFile()

    def _read_outputs():
        stdout_file.seek(0)
        stderr_file.seek(0)
        return (
            stdout_file.read().decode(errors="replace"),
            stderr_file.read().decode(errors="replace"),
        )

    try:
        memgraph_proc = subprocess.Popen(memgraph_cmd, stdout=stdout_file, stderr=stderr_file)
    except BaseException:
        stdout_file.close()
        stderr_file.close()
        raise

    try:
        # Wait for the server to be ready
        wait_for_server(memgraph_proc, port, timeout=start_timeout)
    except BaseException:
        # A server that never opened its port recovered nothing to compare, so
        # there is no durability result here to report on. The shutdown below
        # refuses in its own terms, one of which reads as though the recovered
        # data were wrong; going through it would name the wrong fault.
        if memgraph_proc.poll() is None:
            memgraph_proc.kill()
        memgraph_proc.wait()
        stdout, stderr = _read_outputs()
        stdout_file.close()
        stderr_file.close()
        logger.error(
            f"Memgraph did not start, return code {memgraph_proc.returncode}\n\n"
            f"Stdout:\n{stdout}\n\nStderr:\n{stderr}"
        )
        raise

    body_exc = None
    try:
        yield memgraph_proc  # Give control back to the caller within the context
    except BaseException as exc:
        body_exc = exc
        raise
    finally:
        shutdown_error = None
        try:
            # Cleanup: send SIGINT to Memgraph to shut it down
            logger.info("Shutting down Memgraph server...")
            if memgraph_proc.poll() is None:
                memgraph_proc.send_signal(signal.SIGINT)

            try:
                memgraph_proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                logger.error("Memgraph process is still running after terminate, force kill.")
                memgraph_proc.kill()
                try:
                    memgraph_proc.wait(timeout=3)
                    stdout, stderr = _read_outputs()
                    shutdown_error = RuntimeError(
                        f"Memgraph process had to be killed, durability maybe incorrect\n\nStdout:\n{stdout}\n\nStderr:\n{stderr}"
                    )
                except subprocess.TimeoutExpired:
                    shutdown_error = RuntimeError("Memgraph process is in bad state and could not be killed.")

            if shutdown_error is None:
                if memgraph_proc.returncode is None:
                    shutdown_error = RuntimeError(
                        "Memgraph process did not terminate properly (possibly hung after kill)."
                    )
                elif memgraph_proc.returncode != 0:
                    stdout, stderr = _read_outputs()
                    shutdown_error = RuntimeError(
                        f"Memgraph exited with non-zero return code: {memgraph_proc.returncode}\n\nStdout:\n{stdout}\n\nStderr:\n{stderr}"
                    )
                else:
                    logger.info(f"Memgraph process finished with return code: {memgraph_proc.returncode}")
        finally:
            stdout_file.close()
            stderr_file.close()

        if shutdown_error is not None:
            if body_exc is not None:
                logger.error(f"Memgraph shutdown error after test failure: {shutdown_error}")
                if hasattr(body_exc, "add_note"):
                    body_exc.add_note(f"Memgraph shutdown diagnosis: {shutdown_error}")
            else:
                raise shutdown_error
