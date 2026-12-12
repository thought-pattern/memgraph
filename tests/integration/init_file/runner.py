import argparse
import os
import subprocess
import sys
import tempfile
import time

SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
PROJECT_DIR = os.path.normpath(os.path.join(SCRIPT_DIR, "..", "..", ".."))
BUILD_DIR = os.path.join(PROJECT_DIR, "build")
INIT_FILE = os.path.join(SCRIPT_DIR, "auth.cypherl")
SIGNAL_SIGTERM = 15
BOLT_PORT = int(os.environ.get("MG_INTEGRATION_BOLT_PORT", 7687))
MONITORING_PORT = int(os.environ.get("MG_INTEGRATION_MONITORING_PORT", 7444))
METRICS_PORT = int(os.environ.get("MG_INTEGRATION_METRICS_PORT", 9091))
PORT_ARGS = [f"--bolt-port={BOLT_PORT}", f"--monitoring-port={MONITORING_PORT}", f"--metrics-port={METRICS_PORT}"]


def wait_for_server(port, process=None, delay=0.1):
    cmd = ["nc", "-z", "-w", "1", "127.0.0.1", str(port)]
    while subprocess.call(cmd) != 0:
        if process is not None and process.poll() is not None:
            raise RuntimeError(f"Memgraph process exited prematurely with code {process.returncode}")
        time.sleep(0.01)
    if process is not None and process.poll() is not None:
        raise RuntimeError(f"Memgraph process exited prematurely with code {process.returncode}")
    time.sleep(delay)


def prepare_memgraph(memgraph_args):
    if "--metrics-format=OpenMetrics" not in memgraph_args:
        memgraph_args = memgraph_args + ["--metrics-format=OpenMetrics"]
    memgraph_args = memgraph_args + PORT_ARGS
    memgraph = subprocess.Popen(list(map(str, memgraph_args)))
    try:
        time.sleep(0.1)
        if memgraph.poll() is not None:
            raise RuntimeError(f"Memgraph process died prematurely with code {memgraph.returncode}!")
        wait_for_server(BOLT_PORT, memgraph)
    except BaseException:
        terminate_memgraph(memgraph, check_clean=False)
        raise
    return memgraph


def terminate_memgraph(memgraph, check_clean=True):
    if memgraph is None:
        return
    if memgraph.poll() is None:
        memgraph.terminate()
        try:
            memgraph.wait(timeout=30)
        except subprocess.TimeoutExpired:
            memgraph.kill()
            memgraph.wait()
            if check_clean:
                raise RuntimeError("Memgraph process did not terminate in time!")
    else:
        memgraph.wait()
    if check_clean and memgraph.returncode != 0:
        raise RuntimeError(f"Memgraph process didn't exit cleanly (code {memgraph.returncode})!")


def execute_test_restart_memgraph_with_init_file(memgraph_binary: str, tester_binary: str) -> None:
    with tempfile.TemporaryDirectory() as storage_directory:
        tester_args = [tester_binary, "--port", str(BOLT_PORT), "--username", "memgraph1", "--password", "1234"]
        memgraph_cmd = [memgraph_binary, "--data-directory", storage_directory, "--init-file", INIT_FILE]
        for _ in range(2):
            memgraph = prepare_memgraph(memgraph_cmd)
            failed = False
            try:
                subprocess.run(tester_args, stdout=subprocess.PIPE, check=True)
            except BaseException:
                failed = True
                raise
            finally:
                terminate_memgraph(memgraph, check_clean=not failed)


if __name__ == "__main__":
    memgraph_binary = os.path.join(PROJECT_DIR, "build", "memgraph")
    tester_binary = os.path.join(BUILD_DIR, "tests", "integration", "init_file", "tester")

    parser = argparse.ArgumentParser()
    parser.add_argument("--memgraph", default=memgraph_binary)
    parser.add_argument("--tester", default=tester_binary)
    args = parser.parse_args()

    execute_test_restart_memgraph_with_init_file(args.memgraph, args.tester)
    sys.exit(0)
