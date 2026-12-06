import json
import sys
from textwrap import dedent

from graphql_server import *
import pytest

EXPECTED_SETUP = '{"data": {"setup": true}}'


def assert_teardown_succeeded(response):
    assert response is not None and getattr(response, "status_code", 200) < 400
    payload = json.loads(response.text)
    assert "errors" not in payload
    assert isinstance(payload.get("data", {}).get("teardown"), int)


@pytest.fixture
def query_server() -> GraphQLServer:
    return GraphQLServer("./sorting.js")


def test_sorting(query_server):
    assert_teardown_succeeded(query_server.send_query("mutation { teardown }"))
    setup_response = query_server.send_query("mutation { setup }")
    assert server_returned_expected(EXPECTED_SETUP, setup_response)

    test_failed = False
    try:
        query = dedent(
            """\
            query {
                movies(sort: [{ runtime: ASC }]) {
                    title
                    runtime
                }
            }
            """
        ).strip()

        gotten = query_server.send_query(query)
        expected_result = dedent(
            """\
            {
                "data": {
                    "movies": [
                    {
                        "title": "Spirited Away",
                        "runtime": 125
                    },
                    {
                        "title": "Parasite",
                        "runtime": 132
                    },
                    {
                        "title": "The Matrix",
                        "runtime": 136
                    },
                    {
                        "title": "Inception",
                        "runtime": 148
                    },
                    {
                        "title": "Interstellar",
                        "runtime": 169
                    }
                    ]
                }
            }
            """
        ).strip()
        assert server_returned_expected(expected_result, gotten)
    except BaseException:
        test_failed = True
        raise
    finally:
        teardown_response = query_server.send_query("mutation { teardown }")
        if not test_failed:
            assert_teardown_succeeded(teardown_response)


def test_sorting_in_relationship(query_server):
    assert_teardown_succeeded(query_server.send_query("mutation { teardown }"))
    setup_response = query_server.send_query("mutation { setup }")
    assert server_returned_expected(EXPECTED_SETUP, setup_response)

    test_failed = False
    try:
        query = dedent(
            """\
            query {
            movies(sort: [{ runtime: ASC }]) {
                title
                runtime
                actors(sort: [{ surname: ASC }]) {
                surname
                }
            }
            }
            """
        ).strip()

        gotten = query_server.send_query(query)
        expected_result = dedent(
            """\
            {
                "data": {
                    "movies": [
                        {
                            "title": "Spirited Away",
                            "runtime": 125,
                            "actors": [
                                {
                                    "surname": "Hiiragi"
                                }
                            ]
                        },
                        {
                            "title": "Parasite",
                            "runtime": 132,
                            "actors": [
                                {
                                    "surname": "Song"
                                }
                            ]
                        },
                        {
                            "title": "The Matrix",
                            "runtime": 136,
                            "actors": [
                                {
                                    "surname": "Fishburne"
                                },
                                {
                                    "surname": "Moss"
                                },
                                {
                                    "surname": "Reeves"
                                }
                            ]
                        },
                        {
                            "title": "Inception",
                            "runtime": 148,
                            "actors": [
                                {
                                    "surname": "DiCaprio"
                                },
                                {
                                    "surname": "Gordon-Levitt"
                                },
                                {
                                    "surname": "Page"
                                }
                            ]
                        },
                        {
                            "title": "Interstellar",
                            "runtime": 169,
                            "actors": [
                                {
                                    "surname": "McConaughey"
                                }
                            ]
                        }
                    ]
                }
            }
            """
        ).strip()
        assert server_returned_expected(expected_result, gotten)
    except BaseException:
        test_failed = True
        raise
    finally:
        teardown_response = query_server.send_query("mutation { teardown }")
        if not test_failed:
            assert_teardown_succeeded(teardown_response)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-rA"]))
