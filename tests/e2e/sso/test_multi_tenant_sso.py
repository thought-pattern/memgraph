#!/usr/bin/python3

# Copyright 2021 Memgraph Ltd.
#
# Use of this software is governed by the Business Source License
# included in the file licenses/BSL.txt; by using this file, you agree to be bound by the terms of the Business Source
# License, and you may not use this file except in compliance with the Business Source License.
#
# As of the Change Date specified in that file, in accordance with
# the Business Source License, use of this software will be governed
# by the Apache License, Version 2.0, included in the file
# licenses/APL.txt.

import base64
import os
import sys

from common import get_data_path, get_logs_path
import interactive_mg_runner
from neo4j import Auth, GraphDatabase
import neo4j.exceptions
import pytest

interactive_mg_runner.SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
interactive_mg_runner.PROJECT_DIR = os.path.normpath(
    os.path.join(interactive_mg_runner.SCRIPT_DIR, "..", "..", "..", "..")
)
interactive_mg_runner.BUILD_DIR = os.path.normpath(os.path.join(interactive_mg_runner.PROJECT_DIR, "build"))
interactive_mg_runner.MEMGRAPH_BINARY = os.path.normpath(os.path.join(interactive_mg_runner.BUILD_DIR, "memgraph"))

AUTH_MODULE_PATH = os.path.normpath(os.path.join(interactive_mg_runner.SCRIPT_DIR, "dummy_sso_module.py"))
INSTANCE_NAME = "test_instance"
MG_URI = "bolt://localhost:7687"
CLIENT_ERROR_MESSAGE = "Authentication failure"

file = "test_multi_tenant_sso"


def get_instances(test_name: str):
    return {
        INSTANCE_NAME: {
            "args": ["--bolt-port=7687", "--log-level=TRACE", "--data-recovery-on-startup=true"],
            "log_file": f"{get_logs_path(file, test_name)}/test_instance.log",
            "data_directory": f"{get_data_path(file, test_name)}",
            "setup_queries": [],
        }
    }


@pytest.fixture(scope="function")
def multi_tenant_setup(request):
    """Fixture that sets up multi-tenant environment with different roles and databases."""
    test_name = request.function.__name__
    instances = get_instances(test_name)

    # Start Memgraph without SSO first
    try:
        interactive_mg_runner.start_all(instances)

        # Create roles, databases, and permissions
        with GraphDatabase.driver(MG_URI, auth=("", "")) as client:
            with client.session() as session:
                # Create roles with different privilege levels
                session.run("CREATE ROLE admin;").consume()
                session.run("CREATE ROLE architect;").consume()
                session.run("CREATE ROLE user;").consume()
                session.run("CREATE ROLE readonly;").consume()
                session.run("CREATE ROLE limited;").consume()

                # Grant different privilege combinations
                session.run("GRANT ALL PRIVILEGES TO admin;").consume()
                session.run("GRANT ALL PRIVILEGES TO architect;").consume()
                session.run("GRANT MATCH, CREATE, DELETE, SET, REMOVE, INDEX, MULTI_DATABASE_USE TO user;").consume()
                session.run("GRANT MATCH, MULTI_DATABASE_USE TO readonly;").consume()
                session.run("GRANT MATCH, CREATE, MULTI_DATABASE_USE TO limited;").consume()

                for role in ["admin", "architect", "user", "limited"]:
                    session.run(f"GRANT READ, SET PROPERTY {{*}} ON NODES CONTAINING LABELS * TO {role};").consume()
                    session.run(f"GRANT READ, SET PROPERTY {{*}} ON EDGES OF TYPE * TO {role};").consume()
                session.run("GRANT READ {*} ON NODES CONTAINING LABELS * TO readonly;").consume()
                session.run("GRANT READ {*} ON EDGES OF TYPE * TO readonly;").consume()

                # Create databases
                session.run("CREATE DATABASE admin_db;").consume()
                session.run("CREATE DATABASE architect_db;").consume()
                session.run("CREATE DATABASE user_db;").consume()
                session.run("CREATE DATABASE readonly_db;").consume()
                session.run("CREATE DATABASE limited_db;").consume()

                # Grant database access to roles
                session.run("GRANT DATABASE * TO admin;").consume()
                session.run("GRANT DATABASE architect_db TO architect;").consume()
                session.run("GRANT DATABASE user_db TO user;").consume()
                session.run("GRANT DATABASE readonly_db TO readonly;").consume()
                session.run("GRANT DATABASE limited_db TO limited;").consume()

                # Grant different label permissions per database
                # Admin database - admin has full access
                session.run("USE DATABASE admin_db;").consume()
                session.run("GRANT CREATE, READ, UPDATE, DELETE ON NODES CONTAINING LABELS * TO admin;").consume()
                session.run("GRANT CREATE, READ, UPDATE, DELETE ON EDGES OF TYPE * TO admin;").consume()

                # Architect database - architect has full access, admin has full access
                session.run("USE DATABASE architect_db;").consume()
                session.run("GRANT CREATE, READ, UPDATE, DELETE ON NODES CONTAINING LABELS * TO architect;").consume()
                session.run("GRANT CREATE, READ, UPDATE, DELETE ON EDGES OF TYPE * TO architect;").consume()
                session.run("GRANT CREATE, READ, UPDATE, DELETE ON NODES CONTAINING LABELS * TO admin;").consume()
                session.run("GRANT CREATE, READ, UPDATE, DELETE ON EDGES OF TYPE * TO admin;").consume()

                # User database - user has limited access, admin has full access
                session.run("USE DATABASE user_db;").consume()
                session.run("GRANT UPDATE ON NODES CONTAINING LABELS :Person, :Company, :Product TO user;").consume()
                session.run("GRANT READ ON NODES CONTAINING LABELS :Review, :Audit TO user;").consume()
                session.run(
                    "GRANT CREATE, READ, UPDATE, DELETE ON EDGES OF TYPE :WORKS_FOR, CREATE, READ, UPDATE, DELETE ON EDGES OF TYPE :OWNS, CREATE, READ, UPDATE, DELETE ON EDGES OF TYPE :REVIEWS TO user;"
                ).consume()
                session.run("GRANT READ ON EDGES OF TYPE :AUDITS, READ ON EDGES OF TYPE :ADMIN_ACCESS TO user;").consume()
                session.run("GRANT CREATE, READ, UPDATE, DELETE ON NODES CONTAINING LABELS * TO admin;").consume()
                session.run("GRANT CREATE, READ, UPDATE, DELETE ON EDGES OF TYPE * TO admin;").consume()

                # Readonly database - readonly has read-only access, admin has full access
                session.run("USE DATABASE readonly_db;").consume()
                session.run("GRANT READ ON NODES CONTAINING LABELS * TO readonly;").consume()
                session.run("GRANT READ ON EDGES OF TYPE * TO readonly;").consume()
                session.run("GRANT CREATE, READ, UPDATE, DELETE ON NODES CONTAINING LABELS * TO admin;").consume()
                session.run("GRANT CREATE, READ, UPDATE, DELETE ON EDGES OF TYPE * TO admin;").consume()

                # Limited database - limited has restricted access, admin has full access
                session.run("USE DATABASE limited_db;").consume()
                session.run("GRANT READ ON NODES CONTAINING LABELS :Person, :Company TO limited;").consume()
                session.run("DENY * ON NODES CONTAINING LABELS :Audit, :Admin TO limited;").consume()
                session.run("GRANT READ ON EDGES OF TYPE :WORKS_FOR, READ ON EDGES OF TYPE :OWNS TO limited;").consume()
                session.run("DENY * ON EDGES OF TYPE :AUDITS, * ON EDGES OF TYPE :ADMIN_ACCESS TO limited;").consume()
                session.run("GRANT CREATE, READ, UPDATE, DELETE ON NODES CONTAINING LABELS * TO admin;").consume()
                session.run("GRANT CREATE, READ, UPDATE, DELETE ON EDGES OF TYPE * TO admin;").consume()

                # Set main databases for roles
                session.run("SET MAIN DATABASE admin_db FOR admin;").consume()
                session.run("SET MAIN DATABASE architect_db FOR architect;").consume()
                session.run("SET MAIN DATABASE user_db FOR user;").consume()
                session.run("SET MAIN DATABASE readonly_db FOR readonly;").consume()
                session.run("SET MAIN DATABASE limited_db FOR limited;").consume()

        interactive_mg_runner.stop(instances, INSTANCE_NAME)

        # Restart with SSO enabled
        instances[INSTANCE_NAME]["args"].append(f"--auth-module-mappings=saml-entra-id:{AUTH_MODULE_PATH}")
        interactive_mg_runner.start_all(instances)

        yield instances
    finally:
        # Cleanup
        interactive_mg_runner.stop(instances, INSTANCE_NAME, keep_directories=False)


def test_admin_full_privileges(multi_tenant_setup):
    """Test admin user with full privileges across all databases."""

    response = base64.b64encode(b"admin_user").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            # Verify current user
            current_user_result = list(session.run("SHOW CURRENT USER;"))
            assert len(current_user_result) == 1 and current_user_result[0]["user"] == "admin_user"

            # Test access to all databases - admin has full access to all
            for db_name in ["admin_db", "architect_db", "user_db", "readonly_db", "limited_db"]:
                session.run(f"USE DATABASE {db_name};").consume()

                # Should be able to create nodes
                session.run("CREATE (n:TestNode {name: 'admin_test'})").consume()

                # Should be able to create relationships
                session.run("CREATE (n1:Node1)-[:RELATES_TO]->(n2:Node2)").consume()

                # Should be able to create indexes
                session.run("CREATE INDEX ON :TestNode(name)").consume()

                # Should be able to create triggers
                session.run(
                    """CREATE TRIGGER adminTrigger ON () CREATE AFTER COMMIT
                    EXECUTE UNWIND createdVertices AS newNodes SET newNodes.created = timestamp();"""
                ).consume()

            # Test label-based permissions - admin has CRUD on all labels
            session.run("CREATE (p:Person {name: 'John', age: 30})").consume()
            session.run("CREATE (c:Company {name: 'TechCorp'})").consume()
            session.run("CREATE (prod:Product {name: 'Software'})").consume()
            session.run("CREATE (r:Review {rating: 5})").consume()
            session.run("CREATE (a:Audit {action: 'login'})").consume()

            # Should be able to read all labels
            person_result = list(session.run("MATCH (p:Person) RETURN p.name"))
            assert len(person_result) == 1

            # Should be able to update all labels
            session.run("MATCH (p:Person) SET p.age = 31").consume()

            # Should be able to delete all labels
            session.run("MATCH (p:Person) DELETE p").consume()
            session.run("MATCH (c:Company) DELETE c").consume()
            session.run("MATCH (prod:Product) DELETE prod").consume()
            session.run("MATCH (r:Review) DELETE r").consume()
            session.run("MATCH (a:Audit) DELETE a").consume()

            # Test edge type permissions - admin has CRUD on all edge types
            session.run("CREATE (p1:Person {name: 'John'})-[:WORKS_FOR]->(c1:Company {name: 'TechCorp'})").consume()
            session.run("CREATE (p2:Person {name: 'Jane'})-[:OWNS]->(c2:Company {name: 'Startup'})").consume()
            session.run("CREATE (p3:Person {name: 'Bob'})-[:REVIEWS]->(prod:Product {name: 'Software'})").consume()
            session.run("CREATE (p4:Person {name: 'Alice'})-[:AUDITS]->(c3:Company {name: 'AuditCorp'})").consume()
            session.run(
                "CREATE (admin:Admin {role: 'admin'})-[:ADMIN_ACCESS]->(c4:Company {name: 'AdminCorp'})"
            ).consume()

            # Should be able to read all edge types
            works_for_result = list(session.run("MATCH (p:Person)-[:WORKS_FOR]->(c:Company) RETURN p.name, c.name"))
            owns_result = list(session.run("MATCH (p:Person)-[:OWNS]->(c:Company) RETURN p.name, c.name"))
            reviews_result = list(session.run("MATCH (p:Person)-[:REVIEWS]->(prod:Product) RETURN p.name, prod.name"))
            audits_result = list(session.run("MATCH (p:Person)-[:AUDITS]->(c:Company) RETURN p.name, c.name"))
            admin_access_result = list(
                session.run("MATCH (admin:Admin)-[:ADMIN_ACCESS]->(c:Company) RETURN admin.role, c.name")
            )

            assert len(works_for_result) == 1
            assert len(owns_result) == 1
            assert len(reviews_result) == 1
            assert len(audits_result) == 1
            assert len(admin_access_result) == 1

            # Should be able to update edge properties
            session.run("MATCH (p:Person)-[r:WORKS_FOR]->(c:Company) SET r.since = '2023'").consume()
            session.run("MATCH (p:Person)-[r:OWNS]->(c:Company) SET r.percentage = 100").consume()

            # Should be able to delete all edge types
            session.run("MATCH (p:Person)-[r:WORKS_FOR]->(c:Company) DELETE r").consume()
            session.run("MATCH (p:Person)-[r:OWNS]->(c:Company) DELETE r").consume()
            session.run("MATCH (p:Person)-[r:REVIEWS]->(prod:Product) DELETE r").consume()
            session.run("MATCH (p:Person)-[r:AUDITS]->(c:Company) DELETE r").consume()
            session.run("MATCH (admin:Admin)-[r:ADMIN_ACCESS]->(c:Company) DELETE r").consume()


def test_sso_show_current_role_with_multi_role(multi_tenant_setup):
    response = base64.b64encode(b"multi_role_admin").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session(database="admin_db") as session:
            session.run("MATCH (n) RETURN n;").consume()
            # The user should have the architect role that was created in the fixture
            current_roles_result = list(session.run("SHOW CURRENT ROLE;"))
            assert len(current_roles_result) == 1
            assert "admin" in [row["role"] for row in current_roles_result]
            current_roles_result = list(session.run("SHOW CURRENT ROLES;"))
            assert len(current_roles_result) == 1
            assert "admin" in [row["role"] for row in current_roles_result]

        with client.session(database="architect_db") as session:
            session.run("MATCH (n) RETURN n;").consume()
            # The user should have the architect role that was created in the fixture
            current_roles_result = list(session.run("SHOW CURRENT ROLE;"))
            assert len(current_roles_result) == 2
            assert "admin" in [row["role"] for row in current_roles_result]
            assert "architect" in [row["role"] for row in current_roles_result]
            current_roles_result = list(session.run("SHOW CURRENT ROLES;"))
            assert len(current_roles_result) == 2
            assert "admin" in [row["role"] for row in current_roles_result]
            assert "architect" in [row["role"] for row in current_roles_result]

        with client.session(database="user_db") as session:
            session.run("MATCH (n) RETURN n;").consume()
            # The user should have the architect role that was created in the fixture
            current_roles_result = list(session.run("SHOW CURRENT ROLE;"))
            assert len(current_roles_result) == 2
            assert "admin" in [row["role"] for row in current_roles_result]
            assert "user" in [row["role"] for row in current_roles_result]
            current_roles_result = list(session.run("SHOW CURRENT ROLES;"))
            assert len(current_roles_result) == 2
            assert "admin" in [row["role"] for row in current_roles_result]
            assert "user" in [row["role"] for row in current_roles_result]


def test_architect_privileges(multi_tenant_setup):
    """Test architect role with full privileges in architect_db."""

    response = base64.b64encode(b"architect_user").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            # Verify current user
            current_user_result = list(session.run("SHOW CURRENT USER;"))
            assert len(current_user_result) == 1 and current_user_result[0]["user"] == "architect_user"

            # Test access to architect_db only - architect has full access to architect_db
            session.run("USE DATABASE architect_db;").consume()

            # Should be able to create nodes
            session.run("CREATE (n:TestNode {name: 'architect_test'})").consume()

            # Should be able to create relationships
            session.run("CREATE (n1:Node1)-[:RELATES_TO]->(n2:Node2)").consume()

            # Should be able to create indexes
            session.run("CREATE INDEX ON :TestNode(name)").consume()

            # Should be able to create triggers
            session.run(
                """CREATE TRIGGER architectTrigger ON () CREATE AFTER COMMIT
                EXECUTE UNWIND createdVertices AS newNodes SET newNodes.created = timestamp();"""
            ).consume()

            # Should NOT be able to access admin_db
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("USE DATABASE admin_db;").consume()

            # Test label-based permissions for architect in architect_db - has full access
            session.run("USE DATABASE architect_db;").consume()

            # Should be able to CRUD on all labels (full access in architect_db)
            session.run("CREATE (p:Person {name: 'Alice', age: 25})").consume()
            session.run("CREATE (c:Company {name: 'Startup'})").consume()
            session.run("CREATE (prod:Product {name: 'App'})").consume()
            session.run("CREATE (r:Review {rating: 4})").consume()
            session.run("CREATE (a:Audit {action: 'test'})").consume()

            # Should be able to read all labels
            person_result = list(session.run("MATCH (p:Person) RETURN p.name"))
            company_result = list(session.run("MATCH (c:Company) RETURN c.name"))
            product_result = list(session.run("MATCH (prod:Product) RETURN prod.name"))
            review_result = list(session.run("MATCH (r:Review) RETURN r.rating"))
            audit_result = list(session.run("MATCH (a:Audit) RETURN a.action"))

            assert len(person_result) == 1
            assert len(company_result) == 1
            assert len(product_result) == 1
            assert len(review_result) == 1
            assert len(audit_result) == 1

            # Should be able to update all labels
            session.run("MATCH (p:Person) SET p.age = 26").consume()
            session.run("MATCH (c:Company) SET c.name = 'UpdatedStartup'").consume()
            session.run("MATCH (prod:Product) SET prod.version = '1.0'").consume()
            session.run("MATCH (r:Review) SET r.rating = 5").consume()
            session.run("MATCH (a:Audit) SET a.action = 'updated'").consume()

            # Should be able to delete all labels
            session.run("MATCH (p:Person) DELETE p").consume()
            session.run("MATCH (c:Company) DELETE c").consume()
            session.run("MATCH (prod:Product) DELETE prod").consume()
            session.run("MATCH (r:Review) DELETE r").consume()
            session.run("MATCH (a:Audit) DELETE a").consume()

            # Test edge type permissions for architect in architect_db - has full access
            # Should be able to CRUD on all edge types (full access in architect_db)
            session.run(
                "CREATE (p1:Person {name: 'Alice'})-[:WORKS_FOR]->(c1:Company {name: 'ArchitectCorp'})"
            ).consume()
            session.run("CREATE (p2:Person {name: 'Bob'})-[:OWNS]->(c2:Company {name: 'ArchitectStartup'})").consume()
            session.run(
                "CREATE (p3:Person {name: 'Charlie'})-[:REVIEWS]->(prod:Product {name: 'ArchitectApp'})"
            ).consume()
            session.run("CREATE (p4:Person {name: 'David'})-[:AUDITS]->(c3:Company {name: 'AuditCorp'})").consume()
            session.run(
                "CREATE (admin:Admin {role: 'architect'})-[:ADMIN_ACCESS]->(c4:Company {name: 'AdminCorp'})"
            ).consume()

            # Should be able to read all edge types
            works_for_result = list(session.run("MATCH (p:Person)-[:WORKS_FOR]->(c:Company) RETURN p.name, c.name"))
            owns_result = list(session.run("MATCH (p:Person)-[:OWNS]->(c:Company) RETURN p.name, c.name"))
            reviews_result = list(session.run("MATCH (p:Person)-[:REVIEWS]->(prod:Product) RETURN p.name, prod.name"))
            audits_result = list(session.run("MATCH (p:Person)-[:AUDITS]->(c:Company) RETURN p.name, c.name"))
            admin_access_result = list(
                session.run("MATCH (admin:Admin)-[:ADMIN_ACCESS]->(c:Company) RETURN admin.role, c.name")
            )

            assert len(works_for_result) == 1
            assert len(owns_result) == 1
            assert len(reviews_result) == 1
            assert len(audits_result) == 1
            assert len(admin_access_result) == 1

            # Should be able to update all edge types
            session.run("MATCH (p:Person)-[r:WORKS_FOR]->(c:Company) SET r.since = '2023'").consume()
            session.run("MATCH (p:Person)-[r:OWNS]->(c:Company) SET r.percentage = 100").consume()
            session.run("MATCH (p:Person)-[r:REVIEWS]->(prod:Product) SET r.rating = 5").consume()
            session.run("MATCH (p:Person)-[r:AUDITS]->(c:Company) SET r.action = 'updated'").consume()
            session.run("MATCH (admin:Admin)-[r:ADMIN_ACCESS]->(c:Company) SET r.level = 'high'").consume()

            # Should be able to delete all edge types
            session.run("MATCH (p:Person)-[r:WORKS_FOR]->(c:Company) DELETE r").consume()
            session.run("MATCH (p:Person)-[r:OWNS]->(c:Company) DELETE r").consume()
            session.run("MATCH (p:Person)-[r:REVIEWS]->(prod:Product) DELETE r").consume()
            session.run("MATCH (p:Person)-[r:AUDITS]->(c:Company) DELETE r").consume()
            session.run("MATCH (admin:Admin)-[r:ADMIN_ACCESS]->(c:Company) DELETE r").consume()


def test_user_privileges(multi_tenant_setup):
    """Test regular user with limited privileges."""

    response = base64.b64encode(b"multi_role_user").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            # Verify current user
            current_user_result = list(session.run("SHOW CURRENT USER;"))
            assert len(current_user_result) == 1 and current_user_result[0]["user"] == "regular_user"

            # Should NOT be able to access other databases
            for db_name in ["admin_db", "architect_db", "readonly_db", "limited_db"]:
                try:
                    session.run(f"USE DATABASE {db_name};").consume()
                    session.run("CREATE (n:TestNode {name: 'test'})").consume()
                    assert False, f"User should not have access to {db_name}"
                except Exception:
                    pass  # Expected to fail

            # Test label-based permissions for user in user_db - has mixed permissions
            session.run("USE DATABASE user_db;").consume()

            # Should NOT be able to CREATE on Person, Company, Product
            try:
                session.run("CREATE (p:Person {name: 'Bob', age: 35})").consume()
                assert False, "User should not be able to create Person"
            except Exception:
                pass  # Expected to fail
            try:
                session.run("CREATE (c:Company {name: 'Corp'})").consume()
                assert False, "User should not be able to create Company"
            except Exception:
                pass  # Expected to fail
            try:
                session.run("CREATE (prod:Product {name: 'Tool'})").consume()
                assert False, "User should not be able to create Product"
            except Exception:
                pass  # Expected to fail

            # Should be able to UPDATE these labels
            session.run("MATCH (p:Person) SET p.age = 36").consume()
            session.run("MATCH (c:Company) SET c.name = 'NewCorp'").consume()
            session.run("MATCH (prod:Product) SET prod.version = '2.0'").consume()

            # Should be able to READ on Review and Audit
            session.run("MATCH (r:Review {rating: 3}) RETURN *").consume()
            session.run("MATCH (a:Audit {action: 'access'}) RETURN *").consume()

            # Should NOT be able to UPDATE Review and Audit (only READ permission)
            try:
                session.run("MATCH (r:Review) SET r.rating = 5").consume()
                assert False, "User should not be able to update Review with READ permission"
            except Exception:
                pass  # Expected to fail

            try:
                session.run("MATCH (a:Audit) SET a.action = 'logout'").consume()
                assert False, "User should not be able to update Audit with READ permission"
            except Exception:
                pass  # Expected to fail

            # Should NOT be able to DELETE any labels (only UPDATE permission)
            try:
                session.run("MATCH (p:Person) DELETE p").consume()
                assert False, "User should not be able to delete Person with UPDATE permission"
            except Exception:
                pass  # Expected to fail

            # Test edge type permissions for user in user_db - has mixed permissions
            # Should be able to UPDATE on WORKS_FOR, OWNS, REVIEWS
            session.run("CREATE ()-[:WORKS_FOR]->()").consume()
            session.run("CREATE ()-[:OWNS]->()").consume()
            session.run("CREATE ()-[:REVIEWS]->()").consume()

            # Should NOT be able to UPDATE AUDITS and ADMIN_ACCESS (only READ permission)
            try:
                session.run("MATCH (p:Person)-[r:AUDITS]->(c:Company) SET r.action = 'modified'").consume()
                assert False, "User should not be able to update AUDITS with READ permission"
            except Exception:
                pass  # Expected to fail

            try:
                session.run("MATCH (admin:Admin)-[r:ADMIN_ACCESS]->(c:Company) SET r.level = 'high'").consume()
                assert False, "User should not be able to update ADMIN_ACCESS with READ permission"
            except Exception:
                pass  # Expected to fail

            # Should NOT be able to DELETE any edge types (only UPDATE permission)
            try:
                session.run("MATCH (p:Person)-[r:WORKS_FOR]->(c:Company) DELETE r").consume()
                assert False, "User should not be able to delete WORKS_FOR with UPDATE permission"
            except Exception:
                pass  # Expected to fail


def test_readonly_privileges(multi_tenant_setup):
    """Test readonly user with read-only privileges."""

    response = base64.b64encode(b"multi_role_readonly").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            # Verify current user
            current_user_result = list(session.run("SHOW CURRENT USER;"))
            assert len(current_user_result) == 1 and current_user_result[0]["user"] == "readonly_user"

            # Test access to readonly_db only
            session.run("USE DATABASE readonly_db;").consume()

            # Should be able to read data
            session.run("MATCH (n) RETURN n LIMIT 1").consume()

            # Should NOT be able to create nodes
            try:
                session.run("CREATE (n:TestNode {name: 'readonly_test'})").consume()
                assert False, "Readonly user should not be able to create nodes"
            except Exception:
                pass  # Expected to fail

            # Should NOT be able to create relationships
            try:
                session.run("CREATE (n1:Node1)-[:RELATES_TO]->(n2:Node2)").consume()
                assert False, "Readonly user should not be able to create relationships"
            except Exception:
                pass  # Expected to fail

            # Should NOT be able to create indexes
            try:
                session.run("CREATE INDEX ON :TestNode(name)").consume()
                assert False, "Readonly user should not be able to create indexes"
            except Exception:
                pass  # Expected to fail

            # Test label-based permissions for readonly user in readonly_db - has READ access
            session.run("USE DATABASE readonly_db;").consume()

            # Should NOT be able to CREATE all labels (has READ permission on all labels in readonly_db)
            try:
                session.run("CREATE (p:Person {name: 'Charlie', age: 40})").consume()
                assert False, "Readonly user should not be able to create Person"
            except Exception:
                pass  # Expected to fail
            try:
                session.run("CREATE (c:Company {name: 'ReadOnlyCorp'})").consume()
                assert False, "Readonly user should not be able to create Company"
            except Exception:
                pass  # Expected to fail
            try:
                session.run("CREATE (prod:Product {name: 'ReadOnlyProduct'})").consume()
                assert False, "Readonly user should not be able to create Product"
            except Exception:
                pass  # Expected to fail

            # Should be able to read all labels
            session.run("MATCH (p:Person) RETURN p.name").consume()
            session.run("MATCH (c:Company) RETURN c.name").consume()
            session.run("MATCH (prod:Product) RETURN prod.name").consume()
            session.run("MATCH (r:Review) RETURN r.rating").consume()
            session.run("MATCH (a:Audit) RETURN a.action").consume()

            # Should NOT be able to UPDATE any labels (only READ permission)
            try:
                session.run("MATCH (p:Person) SET p.age = 41").consume()
                assert False, "Readonly user should not be able to update Person with READ permission"
            except Exception:
                pass  # Expected to fail

            # Should NOT be able to DELETE any labels (only READ permission)
            try:
                session.run("MATCH (p:Person) DELETE p").consume()
                assert False, "Readonly user should not be able to delete Person with READ permission"
            except Exception:
                pass  # Expected to fail

            # Test edge type permissions for readonly user in readonly_db - has READ access
            # Should NOT be able to CREATE all edge types (has READ permission on all edge types in readonly_db)
            try:
                session.run("CREATE ()-[:WORKS_FOR]->()").consume()
                assert False, "Readonly user should not be able to create WORKS_FOR"
            except Exception:
                pass  # Expected to fail
            try:
                session.run("CREATE ()-[:OWNS]->()").consume()
                assert False, "Readonly user should not be able to create OWNS"
            except Exception:
                pass  # Expected to fail
            try:
                session.run("CREATE ()-[:REVIEWS]->()").consume()
                assert False, "Readonly user should not be able to create REVIEWS"
            except Exception:
                pass  # Expected to fail
            try:
                session.run("CREATE ()-[:AUDITS]->()").consume()
                assert False, "Readonly user should not be able to create AUDITS"
            except Exception:
                pass  # Expected to fail
            try:
                session.run("CREATE ()-[:ADMIN_ACCESS]->()").consume()
                assert False, "Readonly user should not be able to create ADMIN_ACCESS"
            except Exception:
                pass  # Expected to fail

            # Should be able to read all edge types
            session.run("MATCH (p:Person)-[:WORKS_FOR]->(c:Company) RETURN p.name, c.name").consume()
            session.run("MATCH (p:Person)-[:OWNS]->(c:Company) RETURN p.name, c.name").consume()
            session.run("MATCH (p:Person)-[:REVIEWS]->(prod:Product) RETURN p.name, prod.name").consume()
            session.run("MATCH (p:Person)-[:AUDITS]->(c:Company) RETURN p.name, c.name").consume()
            session.run("MATCH (admin:Admin)-[:ADMIN_ACCESS]->(c:Company) RETURN admin.role, c.name").consume()

            # Should NOT be able to UPDATE any edge types (only READ permission)
            try:
                session.run("MATCH (p:Person)-[r:WORKS_FOR]->(c:Company) SET r.since = '2024'").consume()
                assert False, "Readonly user should not be able to update WORKS_FOR with READ permission"
            except Exception:
                pass  # Expected to fail

            # Should NOT be able to DELETE any edge types (only READ permission)
            try:
                session.run("MATCH (p:Person)-[r:WORKS_FOR]->(c:Company) DELETE r").consume()
                assert False, "Readonly user should not be able to delete WORKS_FOR with READ permission"
            except Exception:
                pass  # Expected to fail


def test_limited_privileges(multi_tenant_setup):
    """Test limited user with minimal privileges."""

    # Seed allowed and restricted nodes and edges in limited_db as admin so read filtering is exercised.
    admin_auth = Auth(scheme="saml-entra-id", credentials=base64.b64encode(b"admin_user").decode("utf-8"), principal="")
    with GraphDatabase.driver(MG_URI, auth=admin_auth) as admin_client:
        with admin_client.session() as admin_session:
            admin_session.run("USE DATABASE limited_db;").consume()
            admin_session.run("CREATE (p:Person {name: 'SeedPerson', age: 30})").consume()
            admin_session.run("CREATE (c:Company {name: 'SeedCompany'})").consume()
            admin_session.run("CREATE (a:Audit {action: 'seed_audit'})").consume()
            admin_session.run("CREATE (admin:Admin {role: 'seed_admin'})").consume()
            admin_session.run(
                "CREATE (p1:Person {name: 'Emp'})-[:WORKS_FOR]->(c1:Company {name: 'Corp1'})"
            ).consume()
            admin_session.run(
                "CREATE (p2:Person {name: 'Owner'})-[:OWNS]->(c2:Company {name: 'Corp2'})"
            ).consume()
            admin_session.run(
                "CREATE (p3:Person {name: 'Auditor'})-[:AUDITS]->(c3:Company {name: 'Corp3'})"
            ).consume()
            admin_session.run(
                "CREATE (adm:Admin {role: 'root'})-[:ADMIN_ACCESS]->(c4:Company {name: 'Corp4'})"
            ).consume()

    response = base64.b64encode(b"multi_role_limited").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            # Verify current user
            current_user_result = list(session.run("SHOW CURRENT USER;"))
            assert len(current_user_result) == 1 and current_user_result[0]["user"] == "limited_user"

            # Test access to limited_db only
            session.run("USE DATABASE limited_db;").consume()

            # Should be able to read data
            assert len(list(session.run("MATCH (n) RETURN n LIMIT 1"))) == 1

            # Should NOT be able to create nodes
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE (n:TestNode {name: 'limited_test'})").consume()

            # Should NOT be able to create relationships
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE (n1:Node1)-[:RELATES_TO]->(n2:Node2)").consume()

            # Should NOT be able to create indexes
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE INDEX ON :TestNode(name)").consume()

            # Test label-based permissions for limited user in limited_db - has READ-only access
            session.run("USE DATABASE limited_db;").consume()

            # Should NOT be able to CREATE Person and Company (has READ permission only)
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE (p:Person {name: 'David', age: 45})").consume()

            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE (c:Company {name: 'LimitedCorp'})").consume()

            # Should be able to READ Person and Company
            person_rows = list(session.run("MATCH (p:Person) RETURN p.name"))
            company_rows = list(session.run("MATCH (c:Company) RETURN c.name"))
            assert len(person_rows) >= 1
            assert len(company_rows) >= 1

            # Should NOT be able to see or create Audit and Admin labels (NOTHING permission in limited_db)
            assert list(session.run("MATCH (a:Audit) RETURN a")) == []
            assert list(session.run("MATCH (admin:Admin) RETURN admin")) == []

            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE (a:Audit {action: 'test'})").consume()

            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE (admin:Admin {role: 'admin'})").consume()

            # Should NOT be able to UPDATE any labels (only READ permission)
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("MATCH (p:Person) SET p.age = 46").consume()

            # Should NOT be able to DELETE any labels (only READ permission)
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("MATCH (p:Person) DELETE p").consume()

            # Test edge type permissions for limited user in limited_db - has READ-only access
            # Should NOT be able to CREATE WORKS_FOR and OWNS (has READ permission only)
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE ()-[:WORKS_FOR]->()").consume()

            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE ()-[:OWNS]->()").consume()

            # Should be able to READ WORKS_FOR and OWNS
            works_for_rows = list(session.run("MATCH (p:Person)-[:WORKS_FOR]->(c:Company) RETURN p.name, c.name"))
            owns_rows = list(session.run("MATCH (p:Person)-[:OWNS]->(c:Company) RETURN p.name, c.name"))
            assert len(works_for_rows) == 1
            assert len(owns_rows) == 1

            # Should NOT be able to see or create AUDITS and ADMIN_ACCESS edge types (NOTHING permission)
            assert list(session.run("MATCH ()-[r:AUDITS]->() RETURN r")) == []
            assert list(session.run("MATCH ()-[r:ADMIN_ACCESS]->() RETURN r")) == []

            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE ()-[:AUDITS]->()").consume()

            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE ()-[:ADMIN_ACCESS]->()").consume()

            # Should NOT be able to UPDATE any edge types (only READ permission)
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("MATCH (p:Person)-[r:WORKS_FOR]->(c:Company) SET r.since = '2024'").consume()

            # Should NOT be able to DELETE any edge types (only READ permission)
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("MATCH (p:Person)-[r:WORKS_FOR]->(c:Company) DELETE r").consume()


def test_multi_role_database_switching(multi_tenant_setup):
    """Test user with multiple roles switching between databases."""

    response = base64.b64encode(b"multi_role_architect").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            # Verify current user
            current_user_result = list(session.run("SHOW CURRENT USER;"))
            assert len(current_user_result) == 1 and current_user_result[0]["user"] == "architect_user"

            # Switch between accessible databases - architect has access to architect_db only
            session.run("USE DATABASE architect_db;").consume()
            session.run("CREATE (n:ArchitectNode {name: 'architect_switch'})").consume()

            # Should NOT be able to create UserNode in user_db (user role lacks CREATE on :UserNode)
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("USE DATABASE user_db;").consume()
                session.run("CREATE (n:UserNode {name: 'user_switch'})").consume()

            # Switch back to architect_db
            session.run("USE DATABASE architect_db;").consume()
            result = list(session.run("MATCH (n:ArchitectNode) RETURN n.name"))
            assert len(result) == 1 and result[0]["n.name"] == "architect_switch"


def test_privilege_escalation_prevention(multi_tenant_setup):
    """Test that users cannot escalate privileges through role manipulation."""

    response = base64.b64encode(b"multi_role_user").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            # Verify current user
            current_user_result = list(session.run("SHOW CURRENT USER;"))
            assert len(current_user_result) == 1 and current_user_result[0]["user"] == "regular_user"

            # Should NOT be able to create roles
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE ROLE new_role;").consume()

            # Should NOT be able to grant privileges
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("GRANT ALL PRIVILEGES TO new_role;").consume()

            # Should NOT be able to create databases
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE DATABASE new_db;").consume()


def test_wrong_data_types_handling(multi_tenant_setup):
    """Test handling of wrong data types in role mapping."""

    response = base64.b64encode(b"multi_role_wrong_types").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        # Should fail due to wrong data types
        with pytest.raises((neo4j.exceptions.ServiceUnavailable, neo4j.exceptions.ClientError)):
            with client.session() as session:
                list(session.run("SHOW CURRENT USER;"))


def test_no_main_database_user(multi_tenant_setup):
    """Test user with multiple roles but no main database set."""

    response = base64.b64encode(b"multi_role_no_main").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            current_user_result = list(session.run("SHOW CURRENT USER;"))
            assert len(current_user_result) == 1 and current_user_result[0]["user"] == "no_main_user"

            # On user_db, only the "user" role applies, which grants READ on
            # :Review
            session.run("USE DATABASE user_db;").consume()
            session.run("MATCH (n:Review) RETURN n").consume()

            # On architect_db, only the "architect" role applies, which grants
            # CREATE on all labels.
            session.run("USE DATABASE architect_db;").consume()
            session.run("CREATE (n:Person {name: 'no_main_test'})").consume()


def test_label_based_authorization_hierarchy(multi_tenant_setup):
    """Test the label-based authorization levels."""

    response = base64.b64encode(b"admin_user").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            # Verify current user
            current_user_result = list(session.run("SHOW CURRENT USER;"))
            assert len(current_user_result) == 1 and current_user_result[0]["user"] == "admin_user"

            # Test all databases to verify label permissions
            test_databases = ["admin_db", "architect_db", "user_db", "readonly_db", "limited_db"]

            for db_name in test_databases:
                session.run(f"USE DATABASE {db_name};").consume()

                # Create test nodes with different labels
                session.run("CREATE (p:Person {name: 'TestPerson'})").consume()
                session.run("CREATE (c:Company {name: 'TestCompany'})").consume()
                session.run("CREATE (prod:Product {name: 'TestProduct'})").consume()
                session.run("CREATE (r:Review {rating: 4})").consume()
                session.run("CREATE (a:Audit {action: 'test'})").consume()
                session.run("CREATE (admin:Admin {role: 'test'})").consume()

                # Test READ operations
                person_result = list(session.run("MATCH (p:Person) RETURN p.name"))
                company_result = list(session.run("MATCH (c:Company) RETURN c.name"))
                product_result = list(session.run("MATCH (prod:Product) RETURN prod.name"))
                review_result = list(session.run("MATCH (r:Review) RETURN r.rating"))
                audit_result = list(session.run("MATCH (a:Audit) RETURN a.action"))
                admin_result = list(session.run("MATCH (admin:Admin) RETURN admin.role"))

                # All should be readable by admin
                assert len(person_result) == 1
                assert len(company_result) == 1
                assert len(product_result) == 1
                assert len(review_result) == 1
                assert len(audit_result) == 1
                assert len(admin_result) == 1

                # Test UPDATE operations
                session.run("MATCH (p:Person) SET p.name = 'UpdatedPerson'").consume()
                session.run("MATCH (c:Company) SET c.name = 'UpdatedCompany'").consume()
                session.run("MATCH (prod:Product) SET prod.name = 'UpdatedProduct'").consume()
                session.run("MATCH (r:Review) SET r.rating = 5").consume()
                session.run("MATCH (a:Audit) SET a.action = 'updated'").consume()
                session.run("MATCH (admin:Admin) SET admin.role = 'updated'").consume()

                assert [r["v"] for r in session.run("MATCH (p:Person) RETURN p.name AS v")] == ["UpdatedPerson"]
                assert [r["v"] for r in session.run("MATCH (c:Company) RETURN c.name AS v")] == ["UpdatedCompany"]
                assert [r["v"] for r in session.run("MATCH (prod:Product) RETURN prod.name AS v")] == ["UpdatedProduct"]
                assert [r["v"] for r in session.run("MATCH (r:Review) RETURN r.rating AS v")] == [5]
                assert [r["v"] for r in session.run("MATCH (a:Audit) RETURN a.action AS v")] == ["updated"]
                assert [r["v"] for r in session.run("MATCH (admin:Admin) RETURN admin.role AS v")] == ["updated"]

                # Test DELETE operations
                session.run("MATCH (p:Person) DELETE p").consume()
                session.run("MATCH (c:Company) DELETE c").consume()
                session.run("MATCH (prod:Product) DELETE prod").consume()
                session.run("MATCH (r:Review) DELETE r").consume()
                session.run("MATCH (a:Audit) DELETE a").consume()
                session.run("MATCH (admin:Admin) DELETE admin").consume()

                assert list(session.run("MATCH (p:Person) RETURN p")) == []
                assert list(session.run("MATCH (c:Company) RETURN c")) == []
                assert list(session.run("MATCH (prod:Product) RETURN prod")) == []
                assert list(session.run("MATCH (r:Review) RETURN r")) == []
                assert list(session.run("MATCH (a:Audit) RETURN a")) == []
                assert list(session.run("MATCH (admin:Admin) RETURN admin")) == []


def test_label_permission_denial(multi_tenant_setup):
    """Test that users cannot access labels they don't have permission for."""

    # Seed restricted nodes as admin so read filtering is exercised against real data.
    admin_auth = Auth(scheme="saml-entra-id", credentials=base64.b64encode(b"admin_user").decode("utf-8"), principal="")
    with GraphDatabase.driver(MG_URI, auth=admin_auth) as admin_client:
        with admin_client.session() as admin_session:
            admin_session.run("USE DATABASE limited_db;").consume()
            admin_session.run("CREATE (a:Audit {action: 'seed_denied'})").consume()
            admin_session.run("CREATE (admin:Admin {role: 'seed_denied'})").consume()

    # Test limited user with NOTHING permission on Audit and Admin
    response = base64.b64encode(b"multi_role_limited").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            session.run("USE DATABASE limited_db;").consume()

            # Should NOT be able to see Audit nodes (NOTHING permission)
            try:
                audit_nodes = list(session.run("MATCH (a:Audit) RETURN a"))
            except neo4j.exceptions.ClientError:
                audit_nodes = []
            assert len(audit_nodes) == 0, "Limited user should not see Audit nodes with NOTHING permission"

            # Should NOT be able to see Admin nodes (NOTHING permission)
            try:
                admin_nodes = list(session.run("MATCH (admin:Admin) RETURN admin"))
            except neo4j.exceptions.ClientError:
                admin_nodes = []
            assert len(admin_nodes) == 0, "Limited user should not see Admin nodes with NOTHING permission"

            # Should NOT be able to create Audit or Admin nodes
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE (a:Audit {action: 'denied'})").consume()

            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE (admin:Admin {role: 'denied'})").consume()


def test_edge_type_authorization_hierarchy(multi_tenant_setup):
    """Test the edge type authorization levels"""

    response = base64.b64encode(b"admin_user").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            # Verify current user
            current_user_result = list(session.run("SHOW CURRENT USER;"))
            assert len(current_user_result) == 1 and current_user_result[0]["user"] == "admin_user"

            # Test all databases to verify edge type permissions
            test_databases = ["admin_db", "architect_db", "user_db", "readonly_db", "limited_db"]

            for db_name in test_databases:
                session.run(f"USE DATABASE {db_name};").consume()

                # Create test nodes and relationships with different edge types
                session.run(
                    "CREATE (p1:Person {name: 'TestPerson1'})-[:WORKS_FOR]->(c1:Company {name: 'TestCompany1'})"
                ).consume()
                session.run(
                    "CREATE (p2:Person {name: 'TestPerson2'})-[:OWNS]->(c2:Company {name: 'TestCompany2'})"
                ).consume()
                session.run(
                    "CREATE (p3:Person {name: 'TestPerson3'})-[:REVIEWS]->(prod:Product {name: 'TestProduct'})"
                ).consume()
                session.run(
                    "CREATE (p4:Person {name: 'TestPerson4'})-[:AUDITS]->(c3:Company {name: 'TestCompany3'})"
                ).consume()
                session.run(
                    "CREATE (admin:Admin {role: 'test'})-[:ADMIN_ACCESS]->(c4:Company {name: 'TestCompany4'})"
                ).consume()

                # Test READ operations (should work for all except NOTHING)
                works_for_result = list(session.run("MATCH (p:Person)-[:WORKS_FOR]->(c:Company) RETURN p.name, c.name"))
                owns_result = list(session.run("MATCH (p:Person)-[:OWNS]->(c:Company) RETURN p.name, c.name"))
                reviews_result = list(
                    session.run("MATCH (p:Person)-[:REVIEWS]->(prod:Product) RETURN p.name, prod.name")
                )
                audits_result = list(session.run("MATCH (p:Person)-[:AUDITS]->(c:Company) RETURN p.name, c.name"))
                admin_access_result = list(
                    session.run("MATCH (admin:Admin)-[:ADMIN_ACCESS]->(c:Company) RETURN admin.role, c.name")
                )

                # All should be readable by admin
                assert len(works_for_result) == 1
                assert len(owns_result) == 1
                assert len(reviews_result) == 1
                assert len(audits_result) == 1
                assert len(admin_access_result) == 1

                # Test UPDATE operations
                session.run("MATCH (p:Person)-[r:WORKS_FOR]->(c:Company) SET r.since = '2023'").consume()
                session.run("MATCH (p:Person)-[r:OWNS]->(c:Company) SET r.percentage = 100").consume()
                session.run("MATCH (p:Person)-[r:REVIEWS]->(prod:Product) SET r.rating = 5").consume()
                session.run("MATCH (p:Person)-[r:AUDITS]->(c:Company) SET r.action = 'updated'").consume()
                session.run("MATCH (admin:Admin)-[r:ADMIN_ACCESS]->(c:Company) SET r.level = 'high'").consume()

                assert [
                    r["v"] for r in session.run("MATCH (p:Person)-[r:WORKS_FOR]->(c:Company) RETURN r.since AS v")
                ] == ["2023"]
                assert [
                    r["v"] for r in session.run("MATCH (p:Person)-[r:OWNS]->(c:Company) RETURN r.percentage AS v")
                ] == [100]
                assert [
                    r["v"] for r in session.run("MATCH (p:Person)-[r:REVIEWS]->(prod:Product) RETURN r.rating AS v")
                ] == [5]
                assert [
                    r["v"] for r in session.run("MATCH (p:Person)-[r:AUDITS]->(c:Company) RETURN r.action AS v")
                ] == ["updated"]
                assert [
                    r["v"] for r in session.run("MATCH (admin:Admin)-[r:ADMIN_ACCESS]->(c:Company) RETURN r.level AS v")
                ] == ["high"]

                # Test DELETE operations
                session.run("MATCH (p:Person)-[r:WORKS_FOR]->(c:Company) DELETE r").consume()
                session.run("MATCH (p:Person)-[r:OWNS]->(c:Company) DELETE r").consume()
                session.run("MATCH (p:Person)-[r:REVIEWS]->(prod:Product) DELETE r").consume()
                session.run("MATCH (p:Person)-[r:AUDITS]->(c:Company) DELETE r").consume()
                session.run("MATCH (admin:Admin)-[r:ADMIN_ACCESS]->(c:Company) DELETE r").consume()

                assert list(session.run("MATCH ()-[r:WORKS_FOR]->() RETURN r")) == []
                assert list(session.run("MATCH ()-[r:OWNS]->() RETURN r")) == []
                assert list(session.run("MATCH ()-[r:REVIEWS]->() RETURN r")) == []
                assert list(session.run("MATCH ()-[r:AUDITS]->() RETURN r")) == []
                assert list(session.run("MATCH ()-[r:ADMIN_ACCESS]->() RETURN r")) == []


def test_edge_type_permission_denial(multi_tenant_setup):
    """Test that users cannot access edge types they don't have permission for."""

    # Seed restricted edges as admin so read filtering is exercised against real data.
    admin_auth = Auth(scheme="saml-entra-id", credentials=base64.b64encode(b"admin_user").decode("utf-8"), principal="")
    with GraphDatabase.driver(MG_URI, auth=admin_auth) as admin_client:
        with admin_client.session() as admin_session:
            admin_session.run("USE DATABASE limited_db;").consume()
            admin_session.run(
                "CREATE (p:Person {name: 'Auditor'})-[:AUDITS]->(c:Company {name: 'AuditCorp'})"
            ).consume()
            admin_session.run(
                "CREATE (admin:Admin {role: 'root'})-[:ADMIN_ACCESS]->(c:Company {name: 'AdminCorp'})"
            ).consume()

    # Test limited user with NOTHING permission on AUDITS and ADMIN_ACCESS
    response = base64.b64encode(b"multi_role_limited").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            session.run("USE DATABASE limited_db;").consume()

            # Should NOT be able to see AUDITS edge types (NOTHING permission)
            try:
                audits_result = list(session.run("MATCH (p:Person)-[:AUDITS]->(c:Company) RETURN p.name, c.name"))
            except neo4j.exceptions.ClientError:
                audits_result = []
            assert len(audits_result) == 0, "Limited user should not see AUDITS edge types with NOTHING permission"

            # Should NOT be able to see ADMIN_ACCESS edge types (NOTHING permission)
            try:
                admin_access_result = list(
                    session.run("MATCH (admin:Admin)-[:ADMIN_ACCESS]->(c:Company) RETURN admin.role, c.name")
                )
            except neo4j.exceptions.ClientError:
                admin_access_result = []
            assert (
                len(admin_access_result) == 0
            ), "Limited user should not see ADMIN_ACCESS edge types with NOTHING permission"

            # Should NOT be able to create AUDITS or ADMIN_ACCESS edge types
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE (p:Person {name: 'denied'})-[:AUDITS]->(c:Company {name: 'denied'})").consume()

            with pytest.raises(neo4j.exceptions.ClientError):
                session.run(
                    "CREATE (admin:Admin {role: 'denied'})-[:ADMIN_ACCESS]->(c:Company {name: 'denied'})"
                ).consume()


def test_privileges_per_role_and_database(multi_tenant_setup):
    """Test that privileges are correctly assigned per role and database."""

    response = base64.b64encode(b"multi_role_admin").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    def _priv_pairs(rows):
        return {(row["privilege"], row["effective"]) for row in rows}

    all_labels_crud = (
        "CREATE, READ, UPDATE(SET LABEL, REMOVE LABEL, SET PROPERTY, CREATE EDGE, DELETE EDGE), DELETE ON ALL LABELS"
    )
    all_edges_crud = "CREATE, READ, UPDATE(SET PROPERTY), DELETE ON ALL EDGE_TYPES"

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            # Check admin privileges - should have full access on admin_db
            admin_privs = _priv_pairs(list(session.run("SHOW PRIVILEGES FOR admin ON MAIN;")))
            for priv in ("MATCH", "CREATE", "DELETE", "SET", "AUTH", "MULTI_DATABASE_EDIT", "MULTI_DATABASE_USE"):
                assert (priv, "GRANT") in admin_privs, f"Admin missing {priv} grant"
            assert (all_labels_crud, "GRANT") in admin_privs
            assert (all_edges_crud, "GRANT") in admin_privs
            assert not any(eff == "DENY" for _, eff in admin_privs)

            # Check architect privileges - should have full access on architect_db
            architect_privs = _priv_pairs(list(session.run("SHOW PRIVILEGES FOR architect ON MAIN;")))
            for priv in ("MATCH", "CREATE", "DELETE", "SET", "AUTH", "MULTI_DATABASE_EDIT", "MULTI_DATABASE_USE"):
                assert (priv, "GRANT") in architect_privs, f"Architect missing {priv} grant"
            assert (all_labels_crud, "GRANT") in architect_privs
            assert (all_edges_crud, "GRANT") in architect_privs
            assert not any(eff == "DENY" for _, eff in architect_privs)

            # Check user privileges - should have scoped grants on user_db
            user_privs = _priv_pairs(list(session.run("SHOW PRIVILEGES FOR user ON MAIN;")))
            for priv in ("MATCH", "CREATE", "DELETE", "SET", "REMOVE", "INDEX", "MULTI_DATABASE_USE"):
                assert (priv, "GRANT") in user_privs, f"User missing {priv} grant"
            for priv in ("AUTH", "MULTI_DATABASE_EDIT"):
                assert (priv, "GRANT") not in user_privs, f"User should not have {priv} grant"
            assert (
                "UPDATE(SET LABEL, REMOVE LABEL, SET PROPERTY, CREATE EDGE, DELETE EDGE) ON NODES CONTAINING LABELS :Company, :Person, :Product MATCHING ANY",
                "GRANT",
            ) in user_privs
            assert ("READ ON NODES CONTAINING LABELS :Audit, :Review MATCHING ANY", "GRANT") in user_privs
            for edge_type in ("WORKS_FOR", "OWNS", "REVIEWS"):
                assert (f"CREATE, READ, UPDATE(SET PROPERTY), DELETE ON EDGES OF TYPE :{edge_type}", "GRANT") in user_privs
            for edge_type in ("AUDITS", "ADMIN_ACCESS"):
                assert (f"READ ON EDGES OF TYPE :{edge_type}", "GRANT") in user_privs
            assert not any(eff == "DENY" for _, eff in user_privs)

            # Check readonly privileges - should have READ-only grants on readonly_db
            readonly_privs = _priv_pairs(list(session.run("SHOW PRIVILEGES FOR readonly ON MAIN;")))
            for priv in ("MATCH", "MULTI_DATABASE_USE"):
                assert (priv, "GRANT") in readonly_privs, f"Readonly missing {priv} grant"
            for priv in ("CREATE", "SET", "DELETE", "AUTH", "MULTI_DATABASE_EDIT"):
                assert (priv, "GRANT") not in readonly_privs, f"Readonly should not have {priv} grant"
            assert ("READ ON ALL LABELS", "GRANT") in readonly_privs
            assert ("READ ON ALL EDGE_TYPES", "GRANT") in readonly_privs
            assert not any(eff == "DENY" for _, eff in readonly_privs)

            # Check limited privileges - should have READ grants and explicit DENY rules on limited_db
            limited_privs = _priv_pairs(list(session.run("SHOW PRIVILEGES FOR limited ON MAIN;")))
            for priv in ("MATCH", "CREATE", "MULTI_DATABASE_USE"):
                assert (priv, "GRANT") in limited_privs, f"Limited missing {priv} grant"
            for priv in ("SET", "DELETE", "AUTH", "MULTI_DATABASE_EDIT"):
                assert (priv, "GRANT") not in limited_privs, f"Limited should not have {priv} grant"
            assert ("READ ON NODES CONTAINING LABELS :Company, :Person MATCHING ANY", "GRANT") in limited_privs
            assert (
                "CREATE, READ, UPDATE(SET LABEL, REMOVE LABEL, SET PROPERTY, CREATE EDGE, DELETE EDGE), DELETE ON NODES CONTAINING LABELS :Admin, :Audit MATCHING ANY",
                "DENY",
            ) in limited_privs
            assert ("READ ON EDGES OF TYPE :WORKS_FOR", "GRANT") in limited_privs
            assert ("READ ON EDGES OF TYPE :OWNS", "GRANT") in limited_privs
            assert ("CREATE, READ, UPDATE(SET PROPERTY), DELETE ON EDGES OF TYPE :AUDITS", "DENY") in limited_privs
            assert (
                "CREATE, READ, UPDATE(SET PROPERTY), DELETE ON EDGES OF TYPE :ADMIN_ACCESS",
                "DENY",
            ) in limited_privs


def test_database_access_per_role(multi_tenant_setup):
    """Test that roles have correct database access permissions."""

    response = base64.b64encode(b"multi_role_admin").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            # Admin should have access to all databases
            session.run("USE DATABASE admin_db;").consume()
            session.run("USE DATABASE architect_db;").consume()
            session.run("USE DATABASE user_db;").consume()
            session.run("USE DATABASE readonly_db;").consume()
            session.run("USE DATABASE limited_db;").consume()

            # Test architect access - should only have access to architect_db
            response = base64.b64encode(b"architect_user").decode("utf-8")
            MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

        with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
            with client.session() as session:
                # Should be able to access architect_db
                session.run("USE DATABASE architect_db;").consume()

                # Should NOT be able to access other databases
                for db_name in ["admin_db", "user_db", "readonly_db", "limited_db"]:
                    with pytest.raises(neo4j.exceptions.ClientError):
                        session.run(f"USE DATABASE {db_name};").consume()


def test_show_databases_for_role_sso(multi_tenant_setup):
    """Test SHOW DATABASE PRIVILEGES FOR <role> in SSO context with multiple roles and grants/denies."""

    # Use admin user to test SHOW DATABASE PRIVILEGES FOR <role> functionality
    response = base64.b64encode(b"multi_role_admin").decode("utf-8")
    MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

    with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
        with client.session() as session:
            # Test SHOW DATABASE PRIVILEGES FOR <role> for each role
            # Admin role: should have access to all databases (*)
            result = list(session.run("SHOW DATABASE PRIVILEGES FOR admin;"))
            assert len(result) == 1, f"admin database privileges should return 1 row, got {result}"
            for row in result:
                grants = row.get("grants", [])
                denies = row.get("denies", [])
                # Admin has GRANT DATABASE * TO admin, so should see all databases
                assert grants == "*", f"admin should have access to all databases (*), got {grants}"
                assert denies == [], f"admin should have no denied databases, got {denies}"

            # Architect role: should have access to architect_db only
            result = list(session.run("SHOW DATABASE PRIVILEGES FOR architect;"))
            assert len(result) == 1, f"architect database privileges should return 1 row, got {result}"
            for row in result:
                grants = row.get("grants", [])
                denies = row.get("denies", [])
                assert set(grants) == {
                    "architect_db",
                    "memgraph",
                }, f"architect should see architect_db and memgraph, got {grants}"
                assert denies == [], f"architect should have no denied databases, got {denies}"

            # User role: should have access to user_db only
            result = list(session.run("SHOW DATABASE PRIVILEGES FOR user;"))
            assert len(result) == 1, f"user database privileges should return 1 row, got {result}"
            for row in result:
                grants = row.get("grants", [])
                denies = row.get("denies", [])
                assert set(grants) == {"user_db", "memgraph"}, f"user should see user_db and memgraph, got {grants}"
                assert denies == [], f"user should have no denied databases, got {denies}"

            # Readonly role: should have access to readonly_db only
            result = list(session.run("SHOW DATABASE PRIVILEGES FOR readonly;"))
            assert len(result) == 1, f"readonly database privileges should return 1 row, got {result}"
            for row in result:
                grants = row.get("grants", [])
                denies = row.get("denies", [])
                assert set(grants) == {
                    "readonly_db",
                    "memgraph",
                }, f"readonly should see readonly_db and memgraph, got {grants}"
                assert denies == [], f"readonly should have no denied databases, got {denies}"

            # Limited role: should have access to limited_db only
            result = list(session.run("SHOW DATABASE PRIVILEGES FOR limited;"))
            assert len(result) == 1, f"limited database privileges should return 1 row, got {result}"
            for row in result:
                grants = row.get("grants", [])
                denies = row.get("denies", [])
                assert set(grants) == {
                    "limited_db",
                    "memgraph",
                }, f"limited should see limited_db and memgraph, got {grants}"
                assert denies == [], f"limited should have no denied databases, got {denies}"

            # Test with non-existent role - should return empty or throw error
            try:
                result = list(session.run("SHOW DATABASE PRIVILEGES FOR nonexistent_role;"))
            except neo4j.exceptions.ClientError:
                result = []
            assert len(result) == 0, f"non-existent role should return empty, got {result}"

            # Test that the results match what each role can actually access
            # Verify architect can only access architect_db
            response = base64.b64encode(b"architect_user").decode("utf-8")
            MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

        with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
            with client.session() as session:
                # Should be able to access architect_db
                session.run("USE DATABASE architect_db;").consume()
                session.run("CREATE ({name: 'architect_test'})").consume()

                # Should NOT be able to access other databases
                for db_name in ["admin_db", "user_db", "readonly_db", "limited_db"]:
                    with pytest.raises(neo4j.exceptions.ClientError):
                        session.run(f"USE DATABASE {db_name};").consume()

            # Verify user can only access user_db
            response = base64.b64encode(b"multi_role_user").decode("utf-8")
            MG_AUTH = Auth(scheme="saml-entra-id", credentials=response, principal="")

        with GraphDatabase.driver(MG_URI, auth=MG_AUTH) as client:
            with client.session() as session:
                # Should be able to access user_db
                session.run("USE DATABASE user_db;").consume()
                session.run("CREATE ({name: 'user_test'})").consume()

                # Should NOT be able to access other databases
                for db_name in ["admin_db", "architect_db", "readonly_db", "limited_db"]:
                    with pytest.raises(neo4j.exceptions.ClientError):
                        session.run(f"USE DATABASE {db_name};").consume()


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
