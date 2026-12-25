from concurrent.futures import ThreadPoolExecutor

import pytest

from reply_canary.billing import LUNA, Halt, Usage
from reply_canary.lab.access import Refused, Store


def test_key_lifecycle_and_daily_allowance(tmp_path):
    clock = [100 * 86400]
    store = Store(tmp_path / "lab.db", 55, 10**9, clock=lambda: clock[0])
    token = store.create()
    k = store.verify(token, "ip")
    assert token.encode() not in store.path.read_bytes()
    for i in range(10):
        tx = store.admit(k, f"request-{i}", LUNA.reserve)
        tx.reserve({(1, "A"): LUNA.reserve})
        tx.start((1, "A"))
        tx.end("cancelled", False)
    with pytest.raises(Refused, match="quota"):
        store.admit(k, "next", LUNA.reserve)
    assert store.access(k)["remaining"] == 0 and store.daily_amount() == LUNA.reserve * 10
    clock[0] += 30 * 86400
    with pytest.raises(Refused, match="invalid_key"):
        store.verify(token, "ip")
    store.change(k, 8)
    assert store.verify(token, "ip") == k
    store.change(k)
    with pytest.raises(Refused):
        store.verify(token, "ip")


def test_atomic_money_recovery_and_revocation(tmp_path):
    store = Store(tmp_path / "lab.db", 20, LUNA.reserve)

    def create(i):
        k = store.verify(store.create(), "ip")
        return store.admit(k, "ticket" + str(i), LUNA.reserve)

    a, b = create(1), create(2)

    def take(t):
        try:
            t.reserve({(1, "B"): LUNA.reserve})
            return True
        except Halt:
            return False

    with ThreadPoolExecutor(2) as pool:
        won = list(pool.map(take, [a, b]))
    assert sum(won) == 1
    winner = [a, b][won.index(True)]
    winner.start((1, "B"))
    store.recover()
    assert store.access(winner.owner)["remaining"] == 10
    assert store.daily_amount() == LUNA.reserve
    with pytest.raises(Refused, match="budget"):
        store.admit(winner.owner, "again", LUNA.reserve)
    with pytest.raises(Halt):
        winner.start((1, "B"))


def test_close_price_and_unknown_cache_hold(tmp_path):
    store = Store(tmp_path / "lab.db", 20, 10**9)
    k = store.verify(store.create(), "ip")
    tx = store.admit(k, "test", LUNA.reserve)
    with pytest.raises(Refused, match="busy"):
        store.admit(k, "another", LUNA.reserve)
    tx.prices = {(1, "A"): LUNA}
    tx.reserve({(1, "A"): LUNA.reserve, (1, "B"): LUNA.reserve})
    tx.start((1, "A"))
    u = Usage(prompt=120, completion=5)
    tx.finish((1, "A"), u, None, 1, None)
    with pytest.raises(Halt, match="duplicate"):
        tx.finish((1, "A"), u, None, 1, None)
    store.change(k)
    with pytest.raises(Halt, match="revoked"):
        tx.start((1, "B"))
    tx.end("technical", True)
    tx.end("changed", False)
    assert store.daily_amount() == LUNA.upper(u) and store.access(k)["remaining"] == 10


def test_throttle_persists(tmp_path):
    db = Store(tmp_path / "lab.db")
    for _ in range(10):
        with pytest.raises(Refused, match="invalid_key"):
            db.verify("random", "one")
    with pytest.raises(Refused, match="slow_down"):
        db.verify("random", "one")


def test_wrong_guesses_never_lock_out_a_valid_key(tmp_path):
    db = Store(tmp_path / "lab.db")
    key = db.create()
    for i in range(130):
        with pytest.raises(Refused):
            db.verify("guess", f"address-{i}")
    with pytest.raises(Refused, match="slow_down"):
        db.verify("guess", "fresh-address")
    assert db.verify(key, "address-1")
