"""
structures.py - the five configurations compared in the revised evaluation.

  BPlusTree(auth=False)  plain B+-tree: ordering and lookup, no integrity
  MerkleTree             binary Merkle tree over POs in arrival order; delete = tombstone
  BPlusTree(auth=True)   MB-tree (Li et al., SIGMOD 2006): one B+-tree whose nodes carry
                         SHA-256 digests; no groups, no keyed root, no cache
  ZTV(cache=False)       four risk-group MB-trees + vault root + keyed, rollback-protected tag
  ZTV(cache=True)        as above + verified-object cache bound to the root version

Hashing (all SHA-256):
  record hash      h_j  = H(D_j)                                   (Eq. 51; D_j starts with '[')
  node digest      d_N  = H(0x01 || d_c1 || ... || d_ck)           (leaf: c = record hashes)
  Merkle internal       = H(0x01 || l || r); an odd last node is promoted unchanged
                          (no self-duplication, avoiding the CVE-2012-2459 ambiguity)
  vault root       R    = H(0x02 || d_Low || d_Medium || d_High || d_Critical)
  root tag         tau  = HMAC-SHA256(K, R || counter), counter = 8-byte big-endian
D_j always begins with '[' (0x5B), so record hashes, node digests (0x01) and the vault
root (0x02) are computed over disjoint input domains.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import pickle
from bisect import bisect_left, bisect_right

from records import PO

_sha = hashlib.sha256
NODE = b"\x01"
VAULT = b"\x02"
EMPTY_NODE_DIGEST = _sha(NODE).digest()


def H(b: bytes) -> bytes:
    return _sha(b).digest()


class IntegrityError(Exception):
    pass


def bound_to_key(data: bytes, key: str) -> bool:
    """Key binding (revision, Sec. 5.3): search keys are not hashed, so an authenticated
    read must check that the authenticated bytes D_j belong to the requested key. K_j
    ends with SID_j (Eq. 48), SIDs are unique in the vault, and D_j begins with SID_j
    (Eq. 50), so a prefix comparison suffices; it costs well under a microsecond."""
    return data.startswith(b'["' + key.rsplit("|", 1)[1].encode() + b'",')


class RollbackError(IntegrityError):
    pass


# =====================================================================================
# B+-tree (plain, or MB-tree when auth=True)
# =====================================================================================
class Node:
    __slots__ = ("leaf", "keys", "kids", "hashes", "digest", "parent", "next", "dead")

    def __init__(self, leaf: bool):
        self.leaf = leaf
        self.keys: list = []
        self.kids: list = []      # leaf: PO records; internal: child Nodes
        self.hashes: list = []    # leaf only: record hashes h_j (auth trees)
        self.digest: bytes = EMPTY_NODE_DIGEST
        self.parent: Node | None = None
        self.next: Node | None = None
        self.dead = False

    # Persist without parent / next-leaf pointers (they are rebuilt on open); pickling
    # the leaf chain would recurse once per leaf.
    def __getstate__(self):
        return (self.leaf, self.keys, self.kids, self.hashes, self.digest)

    def __setstate__(self, st):
        self.leaf, self.keys, self.kids, self.hashes, self.digest = st
        self.parent = self.next = None
        self.dead = False


class BPlusTree:
    """B+-tree of order b: a node holds at most b entries (records in a leaf, children in
    an internal node) and, except for the root, at least ceil(b/2) entries.
    Deletion removes the leaf entry (no tombstone) and repairs underflow by borrowing
    from or merging with a sibling. With auth=True every node carries a digest, and
    after each update only the touched nodes and their ancestors are rehashed."""

    def __init__(self, order: int = 32, auth: bool = False):
        if order < 4:
            raise ValueError("order must be >= 4")
        self.b = order
        self.min = (order + 1) // 2
        self.auth = auth
        self.root = Node(leaf=True)
        self.n = 0
        self._touched: list[Node] = []
        self.trusted_root = self.root.digest      # MB-tree: owner-held root digest

    # ---------------------------------------------------------------- search
    def _find_leaf(self, key):
        node = self.root
        while not node.leaf:
            node = node.kids[bisect_right(node.keys, key)]
        return node

    def search(self, key) -> PO | None:
        leaf = self._find_leaf(key)
        i = bisect_left(leaf.keys, key)
        if i < len(leaf.keys) and leaf.keys[i] == key:
            return leaf.kids[i]
        return None

    def height(self) -> int:
        h, node = 1, self.root
        while not node.leaf:
            node = node.kids[0]
            h += 1
        return h

    def __len__(self):
        return self.n

    def items(self):
        node = self.root
        while not node.leaf:
            node = node.kids[0]
        while node is not None:
            yield from zip(node.keys, node.kids)
            node = node.next

    # ---------------------------------------------------------------- authenticated read
    def auth_path_root(self, key):
        """Locate the record, hash its bytes, and recompute the root digest from the
        record up, using the stored digests of the siblings on the path as the
        verification object. Returns (record, recomputed_root) or (None, None)."""
        path = []
        node = self.root
        while not node.leaf:
            j = bisect_right(node.keys, key)
            path.append((node, j))
            node = node.kids[j]
        i = bisect_left(node.keys, key)
        if i >= len(node.keys) or node.keys[i] != key:
            return None, None
        rec = node.kids[i]
        if not bound_to_key(rec.data, key):
            raise IntegrityError(f"record stored under {key} is a different Person Object")
        hs = node.hashes
        cur = H(NODE + b"".join(hs[:i]) + H(rec.data) + b"".join(hs[i + 1:]))
        for parent, j in reversed(path):
            ks = parent.kids
            cur = H(NODE + b"".join([c.digest for c in ks[:j]]) + cur
                    + b"".join([c.digest for c in ks[j + 1:]]))
        return rec, cur

    def auth_search(self, key) -> PO | None:
        """MB-tree authenticated point read against the owner-held root digest."""
        rec, root = self.auth_path_root(key)
        if rec is None:
            return None
        if root != self.trusted_root:
            raise IntegrityError(f"authentication failed for {key}")
        return rec

    # ---------------------------------------------------------------- insert
    def insert(self, key, rec: PO):
        leaf = self._find_leaf(key)
        i = bisect_left(leaf.keys, key)
        if i < len(leaf.keys) and leaf.keys[i] == key:
            raise KeyError(f"duplicate key {key}")
        leaf.keys.insert(i, key)
        leaf.kids.insert(i, rec)
        if self.auth:
            leaf.hashes.insert(i, H(rec.data))
            self._touched.append(leaf)
        self.n += 1
        if len(leaf.kids) > self.b:
            self._split_leaf(leaf)
        if self.auth:
            self._rehash()

    def _split_leaf(self, leaf: Node):
        m = len(leaf.kids) // 2
        right = Node(leaf=True)
        right.keys, leaf.keys = leaf.keys[m:], leaf.keys[:m]
        right.kids, leaf.kids = leaf.kids[m:], leaf.kids[:m]
        if self.auth:
            right.hashes, leaf.hashes = leaf.hashes[m:], leaf.hashes[:m]
            self._touched.append(right)
        right.next, leaf.next = leaf.next, right
        self._insert_in_parent(leaf, right.keys[0], right)

    def _insert_in_parent(self, left: Node, sep, right: Node):
        parent = left.parent
        if parent is None:
            root = Node(leaf=False)
            root.keys, root.kids = [sep], [left, right]
            left.parent = right.parent = root
            self.root = root
            if self.auth:
                self._touched.append(root)
            return
        j = parent.kids.index(left)
        parent.keys.insert(j, sep)
        parent.kids.insert(j + 1, right)
        right.parent = parent
        if len(parent.kids) > self.b:
            self._split_internal(parent)

    def _split_internal(self, node: Node):
        m = len(node.kids) // 2                # left keeps m children, m-1 keys
        sep = node.keys[m - 1]
        right = Node(leaf=False)
        right.keys, right.kids = node.keys[m:], node.kids[m:]
        node.keys, node.kids = node.keys[:m - 1], node.kids[:m]
        for c in right.kids:
            c.parent = right
        if self.auth:
            self._touched.append(right)
            self._touched.append(node)
        self._insert_in_parent(node, sep, right)

    # ---------------------------------------------------------------- delete
    def delete(self, key) -> PO | None:
        leaf = self._find_leaf(key)
        i = bisect_left(leaf.keys, key)
        if i >= len(leaf.keys) or leaf.keys[i] != key:
            return None
        leaf.keys.pop(i)
        rec = leaf.kids.pop(i)
        if self.auth:
            leaf.hashes.pop(i)
            self._touched.append(leaf)
        self.n -= 1
        self._repair(leaf)
        if self.auth:
            self._rehash()
        return rec

    def _repair(self, node: Node):
        if node is self.root:
            if not node.leaf and len(node.kids) == 1:          # root collapse
                child = node.kids[0]
                child.parent = None
                node.dead = True
                self.root = child
                if self.auth:
                    self._touched.append(child)
            return
        if len(node.kids) >= self.min:
            return
        parent = node.parent
        j = parent.kids.index(node)
        left = parent.kids[j - 1] if j > 0 else None
        right = parent.kids[j + 1] if j + 1 < len(parent.kids) else None
        if left is not None and len(left.kids) > self.min:
            self._borrow_left(node, left, parent, j)
        elif right is not None and len(right.kids) > self.min:
            self._borrow_right(node, right, parent, j)
        else:
            if left is not None:
                self._merge(left, node, parent, j)
            else:
                self._merge(node, right, parent, j + 1)
            self._repair(parent)

    def _borrow_left(self, node, left, parent, j):
        if node.leaf:
            node.keys.insert(0, left.keys.pop())
            node.kids.insert(0, left.kids.pop())
            if self.auth:
                node.hashes.insert(0, left.hashes.pop())
            parent.keys[j - 1] = node.keys[0]
        else:
            node.keys.insert(0, parent.keys[j - 1])
            c = left.kids.pop()
            node.kids.insert(0, c)
            c.parent = node
            parent.keys[j - 1] = left.keys.pop()
        if self.auth:
            self._touched.append(left)
            self._touched.append(node)

    def _borrow_right(self, node, right, parent, j):
        if node.leaf:
            node.keys.append(right.keys.pop(0))
            node.kids.append(right.kids.pop(0))
            if self.auth:
                node.hashes.append(right.hashes.pop(0))
            parent.keys[j] = right.keys[0]
        else:
            node.keys.append(parent.keys[j])
            c = right.kids.pop(0)
            node.kids.append(c)
            c.parent = node
            parent.keys[j] = right.keys.pop(0)
        if self.auth:
            self._touched.append(right)
            self._touched.append(node)

    def _merge(self, left, right, parent, jr):
        """Merge right (= parent.kids[jr]) into left (= parent.kids[jr-1])."""
        if left.leaf:
            left.keys += right.keys
            left.kids += right.kids
            if self.auth:
                left.hashes += right.hashes
            left.next = right.next
        else:
            left.keys += [parent.keys[jr - 1]] + right.keys
            for c in right.kids:
                c.parent = left
            left.kids += right.kids
        parent.keys.pop(jr - 1)
        parent.kids.pop(jr)
        right.dead = True
        if self.auth:
            self._touched.append(left)
            self._touched.append(parent)

    # ---------------------------------------------------------------- digests
    @staticmethod
    def _node_digest(node: Node) -> bytes:
        if node.leaf:
            return H(NODE + b"".join(node.hashes))
        return H(NODE + b"".join([c.digest for c in node.kids]))

    def _rehash(self):
        """Recompute the digests of the touched nodes and of their ancestors, deepest
        level first. Cost: O(b) bytes hashed per node on the update path(s)."""
        touched, self._touched = self._touched, []
        levels: dict[int, dict[int, Node]] = {}
        for nd in touched:
            if nd.dead:
                continue
            d, p = 0, nd.parent
            while p is not None:
                d += 1
                p = p.parent
            levels.setdefault(d, {})[id(nd)] = nd
        if levels:
            for d in range(max(levels), -1, -1):
                for nd in levels.get(d, {}).values():
                    nd.digest = self._node_digest(nd)
                    if nd.parent is not None:
                        levels.setdefault(d - 1, {})[id(nd.parent)] = nd.parent
        self.trusted_root = self.root.digest

    def relink(self):
        """Rebuild parent and next-leaf pointers after loading from storage."""
        prev = None
        stack = [self.root]
        self.root.parent = None
        while stack:
            nd = stack.pop()
            if nd.leaf:
                if prev is not None:
                    prev.next = nd
                prev = nd
                continue
            for c in nd.kids:
                c.parent = nd
            stack.extend(reversed(nd.kids))
        if prev is not None:
            prev.next = None
        self.n = sum(1 for _ in self.items())

    def rehash_all(self) -> bytes:
        """Recompute every digest from the stored record bytes (used when a vault is
        opened from untrusted storage). Returns the root digest."""
        def visit(nd):
            if nd.leaf:
                nd.hashes = [H(r.data) for r in nd.kids]
            else:
                for c in nd.kids:
                    visit(c)
            nd.digest = self._node_digest(nd)
        visit(self.root)
        return self.root.digest

    # ---------------------------------------------------------------- invariants (tests)
    def check(self):
        """Structural and digest invariants; raises AssertionError on violation."""
        leaves = []

        def visit(nd, lo, hi, depth):
            assert not nd.dead
            if nd is not self.root:
                assert len(nd.kids) >= self.min, "underflow"
            assert len(nd.kids) <= self.b, "overflow"
            assert nd.keys == sorted(nd.keys)
            for k in nd.keys:
                assert (lo is None or k >= lo) and (hi is None or k < hi)
            if nd.leaf:
                assert len(nd.keys) == len(nd.kids)
                if self.auth:
                    assert nd.hashes == [H(r.data) for r in nd.kids]
                    assert nd.digest == self._node_digest(nd)
                leaves.append((nd, depth))
                return
            assert len(nd.kids) == len(nd.keys) + 1
            bounds = [lo] + nd.keys + [hi]
            for i, c in enumerate(nd.kids):
                assert c.parent is nd
                visit(c, bounds[i], bounds[i + 1], depth + 1)
            if self.auth:
                assert nd.digest == self._node_digest(nd)

        visit(self.root, None, None, 1)
        assert len({d for _, d in leaves}) <= 1, "leaves at different depths"
        for (a, _), (b, _) in zip(leaves, leaves[1:]):
            assert a.next is b
        if leaves:
            assert leaves[-1][0].next is None
        assert sum(len(l.kids) for l, _ in leaves) == self.n
        if self.auth:
            assert self.trusted_root == self.root.digest

    # ---------------------------------------------------------------- storage model
    def storage_bytes(self) -> dict:
        """Byte model (documented in README): keys at their UTF-8 length, 8-byte pointers
        (child / record / next-leaf), 32-byte hashes."""
        idx = hashes = nodes = 0
        stack = [self.root]
        while stack:
            nd = stack.pop()
            nodes += 1
            idx += sum(len(k) for k in nd.keys) + 8 * len(nd.kids)
            if nd.leaf:
                idx += 8                                       # next-leaf pointer
                if self.auth:
                    hashes += 32 * len(nd.hashes)
            else:
                stack.extend(nd.kids)
            if self.auth:
                hashes += 32                                   # node digest
        return {"index": idx, "hashes": hashes, "groups": 0, "nodes": nodes}


# =====================================================================================
# Merkle tree baseline (binary, arrival order, append + tombstone)
# =====================================================================================
TOMBSTONE = H(b"\x03TOMBSTONE")


class MerkleTree:
    """Binary Merkle tree whose leaves are H(D_j) in arrival order. New records are
    appended (O(log n) rehashing of the rightmost path); a record is located through a
    key -> position map; deletion replaces the leaf with a tombstone and rehashes the
    path (as in the original submission). The tree provides no ordering."""

    def __init__(self):
        self.levels: list[list[bytes]] = [[]]
        self.recs: list[PO | None] = []
        self.pos: dict[str, int] = {}
        self.trusted_root = EMPTY_NODE_DIGEST

    def __len__(self):
        return len(self.pos)

    def height(self) -> int:
        return len(self.levels)

    def _up(self, i: int):
        lv = self.levels
        l = 0
        while len(lv[l]) > 1:
            if l + 1 == len(lv):
                lv.append([])
            cur = lv[l]
            p = i // 2
            a = cur[2 * p]
            v = H(NODE + a + cur[2 * p + 1]) if 2 * p + 1 < len(cur) else a
            nxt = lv[l + 1]
            if p < len(nxt):
                nxt[p] = v
            else:
                nxt.append(v)
            i = p
            l += 1
        self.trusted_root = lv[l][0]

    def insert(self, key, rec: PO):
        if key in self.pos:
            raise KeyError(f"duplicate key {key}")
        i = len(self.levels[0])
        self.levels[0].append(H(rec.data))
        self.recs.append(rec)
        self.pos[key] = i
        self._up(i)

    def search(self, key):
        i = self.pos.get(key)
        return None if i is None else self.recs[i]

    def auth_search(self, key) -> PO | None:
        """Locate, generate the proof (siblings on the path), verify against the root."""
        i = self.pos.get(key)
        if i is None:
            return None
        rec = self.recs[i]
        proof = []
        j = i
        for lvl in self.levels[:-1]:
            s = j ^ 1
            proof.append((j & 1, lvl[s] if s < len(lvl) else None))
            j //= 2
        cur = H(rec.data)
        for is_right, sib in proof:
            if sib is None:
                continue                       # promoted odd node
            cur = H(NODE + sib + cur) if is_right else H(NODE + cur + sib)
        if cur != self.trusted_root:
            raise IntegrityError(f"authentication failed for {key}")
        return rec

    def update(self, key, rec: PO):
        """In-place leaf update (the original Table 3 'Update')."""
        i = self.pos[key]
        self.recs[i] = rec
        self.levels[0][i] = H(rec.data)
        self._up(i)

    def delete(self, key) -> PO | None:
        i = self.pos.pop(key, None)
        if i is None:
            return None
        rec = self.recs[i]
        self.recs[i] = None
        self.levels[0][i] = TOMBSTONE
        self._up(i)
        return rec

    def check(self):
        lv = self.levels
        for l in range(len(lv) - 1):
            cur, nxt = lv[l], lv[l + 1]
            assert len(nxt) == (len(cur) + 1) // 2
            for p in range(len(nxt)):
                a = cur[2 * p]
                v = H(NODE + a + cur[2 * p + 1]) if 2 * p + 1 < len(cur) else a
                assert nxt[p] == v
        if lv[0]:
            assert len(lv[-1]) == 1 and lv[-1][0] == self.trusted_root

    def storage_bytes(self) -> dict:
        hashes = 32 * sum(len(l) for l in self.levels)
        idx = sum(len(k) + 8 for k in self.pos) + 8 * len(self.recs)   # key map + record pointers
        return {"index": idx, "hashes": hashes, "groups": 0, "nodes": 0}


# =====================================================================================
# Simulated device keystore (key + monotonic counter)
# =====================================================================================
class Keystore:
    """Stands in for the device TEE / keystore: holds the MAC key K and a monotonic
    counter, neither of which is ever written to vault storage. In the prototype both
    live in a separate Python object (stated as simulated in the paper)."""

    def __init__(self, key: bytes | None = None):
        self._key = key if key is not None else os.urandom(32)
        self._counter = 0

    @property
    def counter(self) -> int:
        return self._counter

    def _mac(self, root: bytes, counter: int) -> bytes:
        return hmac.new(self._key, root + counter.to_bytes(8, "big"), hashlib.sha256).digest()

    def advance(self, root: bytes) -> tuple[int, bytes]:
        """Increment the counter and return (counter, tag) for the new root."""
        self._counter += 1
        return self._counter, self._mac(root, self._counter)

    def verify(self, root: bytes, counter: int, tag: bytes) -> None:
        if not hmac.compare_digest(self._mac(root, counter), tag):
            raise IntegrityError("root tag does not verify (forged or tampered root)")
        if counter != self._counter:
            raise RollbackError(f"stale vault state: counter {counter} != keystore {self._counter}")


# =====================================================================================
# Z-Trust Vault
# =====================================================================================
class CacheEntry:
    __slots__ = ("h", "version")

    def __init__(self, h: bytes, version: int):
        self.h = h
        self.version = version


class ZTV:
    """Root -> four risk groups (each an MB-tree ordered by K_j) -> Person Objects.

    Every insertion or deletion updates the affected group's path, the vault root R and
    the tag tau = HMAC(K, R || counter) with a freshly incremented keystore counter.
    An authenticated read recomputes the group root from the record and the vault root
    from the four group digests and compares it with the root verified at open.

    Cache (cache=True): process memory only, never persisted, empty after open().
    An entry holds the record's hash h_j and the root version (counter) under which it
    was verified; it is a hit only if that version equals the current version. A hit
    still re-reads the record from storage and checks H(D_j) == h_j, so a record changed
    in storage after verification is detected. cache_scope='vault' (the design in the
    response letter) invalidates every entry on any update; cache_scope='group' only
    those of the updated group (sound because other groups' digests are unchanged)."""

    def __init__(self, keystore: Keystore, order: int = 32, cache: bool = True,
                 cache_scope: str = "vault"):
        self.ks = keystore
        self.order = order
        self.groups = [BPlusTree(order, auth=True) for _ in range(4)]
        self.cache_on = cache
        self.cache_scope = cache_scope
        self.cache: dict[str, CacheEntry] = {}
        self.group_version = [0, 0, 0, 0]
        self.hits = self.misses = 0
        self._recompute_root()
        self.counter, self.tag = self.ks.advance(self.root)

    # ---------------------------------------------------------------- root and tag
    def _recompute_root(self):
        self.root = H(VAULT + b"".join([g.root.digest for g in self.groups]))

    def _commit(self, rc: int):
        self._recompute_root()
        self.counter, self.tag = self.ks.advance(self.root)
        self.group_version[rc] += 1

    def _version(self, rc: int) -> int:
        return self.counter if self.cache_scope == "vault" else self.group_version[rc]

    # ---------------------------------------------------------------- updates
    def insert(self, rec: PO):
        self.groups[rec.rc].insert(rec.key, rec)
        self._commit(rec.rc)

    def delete(self, key: str) -> PO | None:
        rc = int(key[0])
        rec = self.groups[rc].delete(key)
        if rec is None:
            return None
        self.cache.pop(key, None)
        self._commit(rc)
        return rec

    def replace(self, old_key: str, new: PO):
        """Immutable replacement: delete the old PO, insert the new one (R1.6)."""
        if self.delete(old_key) is None:
            raise KeyError(old_key)
        self.insert(new)

    # ---------------------------------------------------------------- reads
    def search(self, key: str) -> PO | None:
        return self.groups[int(key[0])].search(key)

    def auth_read(self, key: str) -> PO | None:
        rc = int(key[0])
        if self.cache_on:
            e = self.cache.get(key)
            if e is not None and e.version == self._version(rc):
                rec = self.groups[rc].search(key)
                if rec is None or H(rec.data) != e.h:
                    raise IntegrityError(f"record changed in storage after verification: {key}")
                self.hits += 1
                return rec
            self.misses += 1
        g = self.groups[rc]
        rec, groot = g.auth_path_root(key)
        if rec is None:
            return None
        digests = [x.root.digest for x in self.groups]
        digests[rc] = groot
        if H(VAULT + b"".join(digests)) != self.root:
            raise IntegrityError(f"authentication failed for {key}")
        if self.cache_on:
            self.cache[key] = CacheEntry(H(rec.data), self._version(rc))
        return rec

    def __len__(self):
        return sum(len(g) for g in self.groups)

    def group_heights(self) -> list[int]:
        return [g.height() if len(g) else 0 for g in self.groups]

    # ---------------------------------------------------------------- persistence
    def persist(self) -> bytes:
        """Everything that goes to (untrusted) storage. The key, the keystore counter and
        the cache are NOT included."""
        return pickle.dumps({"order": self.order, "groups": self.groups,
                             "root": self.root, "counter": self.counter, "tag": self.tag})

    @classmethod
    def open(cls, blob: bytes, keystore: Keystore, cache: bool = True,
             cache_scope: str = "vault") -> "ZTV":
        """Open a vault from storage: recompute every digest from the record bytes,
        check the recomputed root against the stored root, the tag against K, and the
        counter against the keystore (rollback). The cache starts empty."""
        st = pickle.loads(blob)
        v = cls.__new__(cls)
        v.ks, v.order = keystore, st["order"]
        v.groups = st["groups"]
        v.cache_on, v.cache_scope, v.cache = cache, cache_scope, {}
        v.group_version = [0, 0, 0, 0]
        v.hits = v.misses = 0
        for rc, g in enumerate(v.groups):
            g.relink()
            g.rehash_all()
            g.trusted_root = g.root.digest
            for k, rec in g.items():
                if rec.rc != rc or rec.key != k:
                    raise IntegrityError(f"record {k} stored in the wrong group or under the wrong key")
        v._recompute_root()
        if v.root != st["root"]:
            raise IntegrityError("stored records do not match the stored root")
        keystore.verify(v.root, st["counter"], st["tag"])
        v.counter, v.tag = st["counter"], st["tag"]
        return v

    # ---------------------------------------------------------------- storage model
    def storage_bytes(self) -> dict:
        tot = {"index": 0, "hashes": 0, "groups": 0, "nodes": 0}
        for g in self.groups:
            s = g.storage_bytes()
            for k in ("index", "hashes", "nodes"):
                tot[k] += s[k]
        # group directory (class byte + pointer per group) + vault root + counter + tag
        tot["groups"] = 4 * (1 + 8) + 32 + 8 + 32
        return tot

    def check(self):
        for rc, g in enumerate(self.groups):
            g.check()
            for k, rec in g.items():
                assert rec.rc == rc
        assert self.root == H(VAULT + b"".join([g.root.digest for g in self.groups]))
        self.ks.verify(self.root, self.counter, self.tag)
