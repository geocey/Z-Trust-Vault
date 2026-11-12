"""
test_structures.py - correctness and security tests.   Run:  python3 test_structures.py
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))  # find records.py / structures.py from any working directory

import dataclasses
import os
import pickle
import random
import sys
from pathlib import Path

from records import DATASET, PO, data_dir, dataset_file, load_pos, load_rows, replacement_of, results_dir
from structures import (BPlusTree, IntegrityError, Keystore, MerkleTree, RollbackError,
                        ZTV, H)

DATA = data_dir(Path(__file__).resolve().parent)


def raises(exc, fn, *a):
    try:
        fn(*a)
    except exc:
        return True
    raise AssertionError(f"{exc.__name__} not raised")


def fake_po(i, rc=None):
    rc = random.randrange(4) if rc is None else rc
    key = f"{rc}|{random.random():.12f}|{i:08d}|S{i}"
    return PO(sid=f"S{i}", key=key, rc=rc, data=f'["S{i}",{random.random()}]'.encode())


def test_random_ops():
    """Random inserts and deletes against a dict, invariants checked after every step."""
    random.seed(1)
    for order in (4, 5, 8, 32):
        for auth in (False, True):
            t, ref = BPlusTree(order, auth=auth), {}
            for step in range(3000 if order < 32 else 6000):
                if ref and random.random() < 0.45:
                    k = random.choice(list(ref))
                    assert t.delete(k) is ref.pop(k)
                else:
                    p = fake_po(step)
                    t.insert(p.key, p)
                    ref[p.key] = p
                if step % 7 == 0 or order < 8:
                    t.check()
            t.check()
            assert [k for k, _ in t.items()] == sorted(ref)
            for k in list(ref):                     # delete everything: no tombstones remain
                t.delete(k)
            t.check()
            assert len(t) == 0 and t.root.leaf and t.height() == 1
    print("ok  random insert/delete vs reference, orders 4/5/8/32, plain + MB-tree")


def test_dataset_all_structures():
    pos = load_pos(DATA / dataset_file(1000))
    bt, mb, mk = BPlusTree(32), BPlusTree(32, auth=True), MerkleTree()
    ztv = ZTV(Keystore(), cache=False)
    for p in pos:
        bt.insert(p.key, p); mb.insert(p.key, p); mk.insert(p.key, p); ztv.insert(p)
    for s in (bt, mb, mk, ztv):
        s.check()
    for p in pos:
        assert bt.search(p.key) is p
        assert mb.auth_search(p.key) is p
        assert mk.auth_search(p.key) is p
        assert ztv.auth_read(p.key) is p
    assert ztv.counter == len(pos) + 1
    print(f"ok  1,000 {DATASET} POs: every record found and authenticated in all structures")


def test_mbtree_tamper():
    pos = load_pos(DATA / dataset_file(1000))
    mb = BPlusTree(32, auth=True)
    for p in pos:
        mb.insert(p.key, p)
    leaf = mb._find_leaf(pos[10].key)
    i = leaf.keys.index(pos[10].key)
    leaf.kids[i] = dataclasses.replace(leaf.kids[i], data=leaf.kids[i].data.replace(b"Low", b"Lox", 1) + b" ")
    raises(IntegrityError, mb.auth_search, pos[10].key)
    print("ok  MB-tree detects a modified record")


def test_merkle():
    pos = load_pos(DATA / dataset_file(100))
    mk = MerkleTree()
    for p in pos:
        mk.insert(p.key, p)
    mk.check()
    k = pos[5].key
    mk.delete(k); mk.check()
    assert mk.search(k) is None and mk.levels[0][5] != H(pos[5].data)   # tombstone leaf
    mk.update(pos[6].key, pos[6]); mk.check()
    mk.recs[7] = dataclasses.replace(pos[7], data=pos[7].data + b" ")
    raises(IntegrityError, mk.auth_search, pos[7].key)
    print("ok  Merkle tree: append, tombstone delete, update, tamper detection")


def build_ztv(path, **kw):
    ks = Keystore()
    z = ZTV(ks, **kw)
    for p in load_pos(path):
        z.insert(p)
    return ks, z


def test_ztv_tamper_and_rollback():
    path = DATA / dataset_file(1000)
    pos = load_pos(path)
    ks, z = build_ztv(path)

    # 1. a record modified in storage after the vault was opened
    tgt = pos[100]
    g = z.groups[tgt.rc]
    leaf = g._find_leaf(tgt.key); i = leaf.keys.index(tgt.key)
    orig = leaf.kids[i]
    leaf.kids[i] = dataclasses.replace(orig, data=orig.data + b" ")
    raises(IntegrityError, z.auth_read, tgt.key)
    leaf.kids[i] = orig
    assert z.auth_read(tgt.key) is orig

    # 2. a stored sibling digest modified: neighbours fail
    leaf.hashes[i] = b"\x00" * 32
    j = 0 if i else 1
    z.cache.clear()
    raises(IntegrityError, z.auth_read, leaf.keys[j])
    leaf.hashes[i] = H(orig.data)
    assert z.auth_read(leaf.keys[j]) is not None

    # 3. persist / open round trip; cache empty after restart
    z.auth_read(tgt.key)
    assert z.cache
    blob = z.persist()
    z2 = ZTV.open(blob, ks)
    assert not z2.cache and z2.auth_read(tgt.key) is not None and z2.misses == 1
    z2.check()

    # 4. record modified at rest -> open fails
    st = pickle.loads(blob)
    gg = st["groups"][tgt.rc]; gg.relink()
    lf = gg._find_leaf(tgt.key); ii = lf.keys.index(tgt.key)
    lf.kids[ii] = dataclasses.replace(lf.kids[ii], data=lf.kids[ii].data + b" ")
    raises(IntegrityError, ZTV.open, pickle.dumps(st), ks)

    # 5. record deleted at rest (root and tag left unchanged) -> open fails
    st = pickle.loads(blob)
    gg = st["groups"][tgt.rc]; gg.relink(); gg.delete(tgt.key)
    raises(IntegrityError, ZTV.open, pickle.dumps(st), ks)

    # 6. attacker recomputes the root after deleting a record, but cannot produce a tag
    st["root"] = H(b"\x02" + b"".join([x.rehash_all() for x in st["groups"]]))
    raises(IntegrityError, ZTV.open, pickle.dumps(st), ks)

    # 7. rollback: an older, correctly tagged state is replayed
    old = z2.persist()
    z2.insert(replacement_of(load_rows(path)[0]))
    new = z2.persist()
    raises(RollbackError, ZTV.open, old, ks)
    ZTV.open(new, ks).check()

    # 8. a record moved to another risk group
    st = pickle.loads(new)
    a = st["groups"][tgt.rc]; a.relink()
    b = st["groups"][(tgt.rc + 1) % 4]; b.relink()
    rec = a.delete(tgt.key); b.insert(tgt.key, rec)
    raises(IntegrityError, ZTV.open, pickle.dumps(st), ks)

    # 9. a different key cannot open the vault
    raises(IntegrityError, ZTV.open, new, Keystore())
    print("ok  ZTV: modification, deletion, recomputed root, rollback, regrouping, wrong key")


def test_cache():
    path = DATA / dataset_file(1000)
    rows = load_rows(path)
    pos = load_pos(path)
    for scope in ("vault", "group"):
        ks, z = build_ztv(path, cache=True, cache_scope=scope)
        t = pos[3]
        z.auth_read(t.key); z.auth_read(t.key)
        assert (z.hits, z.misses) == (1, 1)
        other = next(r for r in rows if int(r["composite_key"][0]) != t.rc)
        z.replace(other["composite_key"], replacement_of(other))      # update in another group
        z.auth_read(t.key)
        assert z.hits == (1 if scope == "vault" else 2), (scope, z.hits)
        same = next(r for r in rows if int(r["composite_key"][0]) == t.rc and r["sharing_id"] != t.sid)
        z.replace(same["composite_key"], replacement_of(same))        # update in the same group
        h0 = z.hits
        z.auth_read(t.key)
        assert z.hits == h0                                           # always a miss
        # record changed in storage while its cache entry is valid -> detected on the hit
        z.auth_read(t.key)
        g = z.groups[t.rc]; leaf = g._find_leaf(t.key); i = leaf.keys.index(t.key)
        leaf.kids[i] = dataclasses.replace(leaf.kids[i], data=leaf.kids[i].data + b" ")
        raises(IntegrityError, z.auth_read, t.key)
        # deleted record: entry dropped
        leaf.kids[i] = t
        z.delete(t.key)
        assert t.key not in z.cache and z.auth_read(t.key) is None
    print("ok  cache: hit, invalidation (vault and group scope), tamper on hit, delete")


def test_key_relabel():
    """Substitution by relabelling a search key (records and hashes untouched): a lookup
    for another key must not return this authentic record (key binding, Sec. 5.3)."""
    random.seed(7)
    pos = [fake_po(i, rc=1) for i in range(200)]
    for cache in (False, True):
        v = ZTV(Keystore(), order=4, cache=cache)
        for p in pos:
            v.insert(p)
        leaf = v.groups[1]._find_leaf(pos[0].key)
        a = leaf.keys[0]
        forged = a + "x"                      # sorts in the same slot, names another SID
        leaf.keys[0] = forged
        raises(IntegrityError, v.auth_read, forged)
        raises(IntegrityError, v.groups[1].auth_search, forged)
        leaf.keys[0] = a
        assert v.auth_read(a) is not None
    print("ok  key relabelling (substitution) detected")


if __name__ == "__main__":
    sys.setrecursionlimit(10000)
    test_random_ops()
    test_dataset_all_structures()
    test_mbtree_tamper()
    test_merkle()
    test_ztv_tamper_and_rollback()
    test_cache()
    test_key_relabel()
    print("all tests passed")
