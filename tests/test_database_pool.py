import pytest

from flower_shop.repository.postgres.pool import DatabaseUnavailableError, connect


def test_connect_retries_with_growing_pause_and_then_fails():
    pauses = []
    conninfo = "host=127.0.0.1 port=9 user=nobody dbname=nothing connect_timeout=1"

    with pytest.raises(DatabaseUnavailableError, match="after 3 attempts"):
        connect(conninfo, 2, target="127.0.0.1:9", attempts=3, open_timeout=0.5, sleep=pauses.append)

    assert pauses == [1.0, 2.0]
