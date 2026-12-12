import sys

from neo4j import GraphDatabase
import semver

# NOTE: This assumens memgraph is up and running.
memgrah_version = semver.Version.parse(sys.argv[1])
memgraph_port = int(sys.argv[2])
# Define correct URI and AUTH arguments (no AUTH by default)
URI = f"bolt://localhost:{memgraph_port}"
AUTH = ("", "")

with GraphDatabase.driver(URI, auth=AUTH) as client:
    # Check the connection
    client.verify_connectivity()

    # Create a user in the database
    records, summary, keys = client.execute_query(
        "CREATE (u:User {name: $name, password: $password}) RETURN u.name AS name;",
        name="John",
        password="pass",
        database_="memgraph",
    )

    # Get the result
    assert len(records) == 1 and records[0]["name"] == "John", f"Unexpected create records: {records}"
    for record in records:
        print(record["name"])

    # Print and verify the query counters
    print(summary.counters)
    assert summary.counters.nodes_created == 1, f"Expected 1 node created, got {summary.counters.nodes_created}"

    # Find a user John in the database
    records, summary, keys = client.execute_query(
        "MATCH (u:User {name: $name}) RETURN u.name AS name",
        name="John",
        database_="memgraph",
    )

    # Get the result
    assert len(records) >= 1 and all(
        record["name"] == "John" for record in records
    ), f"Unexpected match records: {records}"
    for record in records:
        print(record["name"])

    # Print the query
    print(summary.query)
