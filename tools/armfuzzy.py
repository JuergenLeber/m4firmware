#!/usr/bin/env python3
"""
armfuzzy.py - name functions in a Cortex-M image from library *sources*
compiled with a different compiler version than the original.

Exact byte matching (armmatch.py) fails when the compiler differs, so this
compares functions by features that survive a compiler change:

  * instruction-class histogram (capstone instruction ids, conditions and
    registers ignored)
  * constants: immediates, memory offsets, literal pool values (pointers to
    RAM/flash are reduced to a marker, peripheral addresses are kept)
  * number of calls, size

and then aligns the function sequence of every object file (source order)
with the function sequence of the image (Smith-Waterman). Linkers keep the
functions of an object together and in order, so neighbours disambiguate
look-alike functions (typical for peripheral drivers).

  armfuzzy.py --image fw.bin --base 0x08000000 [--skip N] \\
      --set O2:dir/O2/*.o --set Os:dir/Os/*.o ... -o syms.txt

Each --set is one build of the same sources (e.g. per optimisation level);
per object the best aligning build is used.
"""
import argparse
import glob
import math
import os
import re
import struct
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS  # noqa: E402
from capstone import arm as A  # noqa: E402
import armdis  # noqa: E402
from sdkmatch import Obj  # noqa: E402
from armmatch import thumb_branch_target, R_ARM_THM_CALL, R_ARM_THM_JUMP24  # noqa: E402

MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
MD.detail = True


def is_ptr(v):
    return 0x20000000 <= v < 0x20030000 or 0x10000000 <= v < 0x10010000 or 0x08000000 <= v < 0x08100000


class Feat:
    def __init__(self, ids, consts, calls, size, callees=()):
        self.callees = list(callees)    # image: target addresses; object: symbol names
        self.ids = Counter(ids)
        self.consts = Counter(consts)
        self.calls = calls
        self.size = size
        self.norm = math.sqrt(sum(v * v for v in self.ids.values())) or 1.0


def insn_feats(ins, ids, consts):
    ids.append(ins.id)
    for o in ins.operands:
        if o.type == A.ARM_OP_IMM and ins.id not in (A.ARM_INS_B, A.ARM_INS_BL, A.ARM_INS_CBZ, A.ARM_INS_CBNZ):
            consts.append(o.imm & 0xffffffff)
        elif o.type == A.ARM_OP_MEM and o.mem.base not in (A.ARM_REG_PC, A.ARM_REG_SP) and o.mem.disp:
            consts.append(("d", o.mem.disp))


def sim(a, b):
    dot = sum(a.ids[k] * b.ids.get(k, 0) for k in a.ids)
    cos = dot / (a.norm * b.norm)
    if not a.consts and not b.consts:
        jac = 1.0
    else:
        inter = sum((a.consts & b.consts).values())
        union = sum((a.consts | b.consts).values())
        jac = inter / union
    s = 0.45 * cos + 0.55 * jac
    r = min(a.size, b.size) / max(a.size, b.size)
    if r < 0.5:
        s *= r / 0.5
    if a.calls != b.calls:
        s *= 0.9 if abs(a.calls - b.calls) == 1 else 0.75
    return s


def weighted(a, b, thresh=0.55):
    """similarity rescaled so that tiny functions (stubs, 'bx lr') add almost
    nothing to an alignment: they look alike in every library"""
    s = sim(a, b)
    w = min(1.0, min(a.size, b.size) / 24)
    return thresh + (s - thresh) * w


# ---------------------------------------------------------------------------

def image_functions(img, base):
    an = armdis.Analyzer(armdis.Image(img, base), [], {}, {})
    an.run([], 98)
    starts = sorted(a for a in an.funcs if a in an.ins)
    out = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else base + len(img)
        ids, consts, calls, callees = [], [], 0, []
        a = s
        last_code = s
        while a < e:
            if a in an.ins:
                ins = an.ins[a]
                insn_feats(ins, ids, consts)
                if ins.id == A.ARM_INS_BL:
                    calls += 1
                if ins.size == 4:
                    t = thumb_branch_target(img, base, a)
                    if t is not None and not (s <= t < e):
                        callees.append(t)
                a += ins.size
                last_code = a
            elif an.data.get(a) == 'lit' and a % 4 == 0:
                v = struct.unpack_from("<I", img, a - base)[0]
                consts.append("ptr" if is_ptr(v) else v)
                a += 4
            elif an.data.get(a) in ('tbb', 'tbh', 'jt'):
                a += 1
            elif a % 4 == 2 and an.data.get(a + 2) == 'lit' and a + 2 < e:
                a += 2      # alignment padding before a literal pool
            else:
                break       # end of function proper
        out.append((s, Feat(ids, consts, calls, max(a, last_code) - s, callees)))
    return out


def object_functions(o):
    """[(name, Feat)] in address (= source) order"""
    res = []
    for si in range(len(o.sh)):
        if not o.is_code(si):
            continue
        sec = o.content(si)
        rel = {off: t for off, t, _, _ in o.relocs.get(si, [])}
        fs = sorted((val & ~1, size, nm) for nm, val, size, bind, typ, sh in o.syms
                    if sh == si and typ == 2 and size and nm)
        at = {val: nm for val, size, nm in fs}

        def callee(off, symi):
            nm, sval, _, _, styp, ssh = o.syms[symi]
            if styp == 3 or not nm:          # section symbol: implicit addend
                t = thumb_branch_target(sec, 0, off)
                return at.get(sval + t - off, "?") if ssh == si and t is not None else "?"
            return nm
        for val, size, nm in fs:
            callees = [callee(off, symi) for off, t, symi, _ in sorted(o.relocs.get(si, []))
                       if t in (R_ARM_THM_CALL, R_ARM_THM_JUMP24) and val <= off < val + size]
            ids, consts, calls = [], [], 0
            code = sec[val:val + size]
            lits = set()
            a = 0
            while a < size:
                if a in lits or any(x <= a for x in lits if x >= 0):
                    break
                insns = list(MD.disasm(code[a:a + 4], val + a, 1))
                if not insns:
                    break
                ins = insns[0]
                if ins.id == A.ARM_INS_IT:
                    n = len(ins.mnemonic) - 1
                    blk = list(MD.disasm(code[a:a + 2 + 4 * n], val + a, 1 + n))
                else:
                    blk = [ins]
                for b in blk:
                    insn_feats(b, ids, consts)
                    if b.id == A.ARM_INS_BL:
                        calls += 1
                    for op in b.operands:
                        if op.type == A.ARM_OP_MEM and op.mem.base == A.ARM_REG_PC and op.mem.index == 0:
                            lits.add(((b.address + 4) & ~3) + op.mem.disp - val)
                    a = b.address + b.size - val
                if blk[-1].id in (A.ARM_INS_TBB, A.ARM_INS_TBH):
                    break
            # literal pool words
            for w in sorted(lits):
                if 0 <= w and w + 4 <= size:
                    if (val + w) in rel:
                        consts.append("ptr")
                    else:
                        v = struct.unpack_from("<I", code, w)[0]
                        consts.append("ptr" if is_ptr(v) else v)
            res.append((nm, Feat(ids, consts, calls, size, callees)))
    return res


def clean(name):
    """sync_window.part.0 -> sync_window (GCC clone suffixes)"""
    return re.sub(r"\.(part|isra|constprop|cold|lto_priv)\.\d+", "", name)


def align(objf, imgf, S, gap=0.25, thresh=0.55):
    # S[i][j] is pre-weighted: see weighted()
    """Smith-Waterman: objf (n), imgf (m), S[i][j] similarity. Returns (score, pairs)."""
    n, m = len(objf), len(imgf)
    H = [[0.0] * (m + 1) for _ in range(n + 1)]
    P = [[None] * (m + 1) for _ in range(n + 1)]
    best, bi, bj = 0.0, 0, 0
    for i in range(1, n + 1):
        Si = S[i - 1]
        Hi, Hp = H[i], H[i - 1]
        Pi = P[i]
        for j in range(1, m + 1):
            d = Hp[j - 1] + (Si[j - 1] - thresh)
            u = Hp[j] - gap          # object function missing in image (gc'd / inlined)
            l = Hi[j - 1] - gap      # extra image function
            h = max(0.0, d, u, l)
            Hi[j] = h
            Pi[j] = 'd' if h == d else ('u' if h == u else ('l' if h == l else None))
            if h > best:
                best, bi, bj = h, i, j
    pairs = []
    i, j = bi, bj
    while i > 0 and j > 0 and H[i][j] > 0:
        p = P[i][j]
        if p == 'd':
            pairs.append((i - 1, j - 1, S[i - 1][j - 1]))
            i, j = i - 1, j - 1
        elif p == 'u':
            i -= 1
        elif p == 'l':
            j -= 1
        else:
            break
    return best, pairs[::-1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--base", type=lambda x: int(x, 0), required=True)
    ap.add_argument("--skip", type=lambda x: int(x, 0), default=0)
    ap.add_argument("--set", action="append", required=True, help="LABEL:glob of .o files")
    ap.add_argument("--min-score", type=float, default=1.0, help="accept objects aligning with this score...")
    ap.add_argument("--min-cover", type=float, default=0.6,
                    help="...or at least this fraction of the object's functions aligned")
    ap.add_argument("--min-cover-score", type=float, default=0.7,
                    help="...with at least this alignment score")
    ap.add_argument("--thresh", type=float, default=0.55,
                    help="similarity at which an aligned pair starts to add to the score")
    ap.add_argument("--min-sim", type=float, default=0.6, help="minimum similarity of a named pair")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()

    img = open(a.image, "rb").read()[a.skip:]
    imgf = image_functions(img, a.base)
    print(f"image functions: {len(imgf)}", file=sys.stderr)

    # per object name -> best (score, label, pairs, funcs)
    best = {}
    for spec in a.set:
        label, pat = spec.split(":", 1)
        for path in sorted(glob.glob(pat)):
            o = Obj("", os.path.basename(path), open(path, "rb").read())
            of = object_functions(o)
            if not of:
                continue
            S = [[weighted(f, g, a.thresh) for _, g in imgf] for _, f in of]
            score, pairs = align(of, imgf, S, thresh=a.thresh)
            pairs = [(i, j, sim(of[i][1], imgf[j][1])) for i, j, _ in pairs]
            key = os.path.basename(path)
            if score > best.get(key, (0,))[0]:
                best[key] = (score, label, pairs, of)

    claims = {}     # image addr -> (sim, name, obj, label, object Feat)
    for key, (score, label, pairs, of) in sorted(best.items()):
        cover = sum(1 for _, _, s in pairs if s >= a.min_sim) / len(of)
        if score < a.min_score and not (cover >= a.min_cover and score >= a.min_cover_score):
            continue
        for i, j, s in pairs:
            if s < a.min_sim:
                continue
            addr = imgf[j][0]
            if s > claims.get(addr, (0,))[0]:
                claims[addr] = (s, clean(of[i][0]), key, label, of[i][1])
        print(f"  {key:32} {label:4} score {score:6.2f}  named {sum(1 for _, _, s in pairs if s >= a.min_sim)}"
              f"/{len(of)}", file=sys.stderr)

    # call graph check: an aligned pair whose calls go to the same number of
    # callees confirms (or refutes) the names of those callees, and names the
    # callees nothing else matched (static helpers, other libraries)
    ifeat = dict(imgf)
    # bodies of the accepted objects' functions, to check names from calls
    ofeat = {}
    for key, (score, label, pairs, of) in best.items():
        for n, f in of:
            ofeat.setdefault(clean(n), f)
    via = {}
    for _ in range(4):
        name_at = {ad: c[1] for ad, c in claims.items()}
        agree, disagree, votes = Counter(), Counter(), defaultdict(Counter)
        weak = set()        # (target, name) only from the leftover rule
        for ad, c in claims.items():
            ic = [t for t in ifeat[ad].callees if t in ifeat]
            oc = [clean(n) for n in c[4].callees]
            # agreement as multisets: block layout (and so call order) differs
            # between compilers; inlining may differ too
            rest = Counter(n for n in oc if n != "?")
            unknown = []
            for t in ic:
                if t in name_at:
                    if rest[name_at[t]] > 0:
                        rest[name_at[t]] -= 1
                        agree[ad] += 1
                    elif len(ic) == len(oc):
                        # same number of calls (no inlining difference), yet a
                        # callee the source does not call
                        disagree[ad] += 1
                else:
                    unknown.append(t)
            if disagree[ad] or not unknown:
                continue
            rest = +rest
            if len(ic) == len(oc) and all(name_at.get(t, n) == n for t, n in zip(ic, oc)):
                for t, n in zip(ic, oc):     # same call sequence: name by position
                    if t not in name_at and n != "?":
                        votes[t][n] += 1
            elif len(rest) == 1 and len(set(unknown)) == 1:
                # one callee left on each side; with differing inlining this
                # is only trusted for functions of the object whose body can
                # be compared (below), external callees need equal call counts
                n = next(iter(rest))
                if len(ic) == len(oc) or n in ofeat:
                    votes[unknown[0]][n] += 1
                    weak.add((unknown[0], n))
        known = set(name_at.values())
        added = 0
        for t, v in votes.items():
            if len(v) == 1:
                (cn, k), = v.items()
                if (t, cn) in weak and cn in ofeat and sim(ofeat[cn], ifeat[t]) < 0.5:
                    continue        # weak evidence for a function that does not look like it
                if cn not in known:
                    claims[t] = (0.0, cn, "call", "", Feat([], [], 0, ifeat[t].size))
                    via[t] = k
                    known.add(cn)
                    added += 1
        if not added:
            break
    bad = [ad for ad in claims if disagree[ad] > agree[ad]]
    for ad in bad:
        print(f"  dropped {claims[ad][1]} at {ad:#x}: callees disagree "
              f"({disagree[ad]} vs {agree[ad]})", file=sys.stderr)
        del claims[ad]
    print(f"call graph: {sum(agree.values())} callee names confirmed, {sum(disagree.values())} contradicted, "
          f"{len(via)} names from calls", file=sys.stderr)

    used = Counter(c[1] for c in claims.values())
    with open(a.out, "w") as fh:
        fh.write("# generated by tools/armfuzzy.py (similarity + sequence alignment against library sources)\n")
        for addr in sorted(claims):
            s, n, key, label = claims[addr][:4]
            if used[n] > 1:
                n = f"{n}_{addr:08x}"
            how = f"called {via[addr]}x from matched code" if key == "call" else f"{key} {label} sim {s:.2f}"
            if key != "call" and agree[addr]:
                how += f", {agree[addr]} callees agree"
            fh.write(f"{addr:#010x}  {n:<40} # {how}\n")
    print(f"named: {len(claims)}", file=sys.stderr)


if __name__ == "__main__":
    main()
