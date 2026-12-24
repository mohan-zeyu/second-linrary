"""The calls of jerasure with which Ceph's clay plugin encodes one stripe or repairs one chunk with the help of d others, transcribed from
ErasureCodeClay.cc.  A clay code cuts every chunk into sub-chunks.  Pairs of them are coupled by a 2+2 code: two of the four are known,
jerasure_matrix_decode() calculates the other two, or one of them.  Between that, a k+m code works on whole planes of sub-chunks."""
import collections

CODES = [(4, 2, 5, 4096), (4, 2, 5, 65536), (8, 4, 11, 4096)]         # k, m, d, bytes of a chunk
C_FROM_U, U_FROM_C, BOTH_OF_ONE, BOTH_OF_OTHER = "0,1", "2,3", "1,3", "0,2"


def calls(what, k, m, d):
    """sub-chunks per chunk; how many calls of jerasure_matrix_decode for each (k, m, erased devices)"""
    q = d - k + 1
    assert (k + m) % q == 0, "shortened codes are not transcribed"
    t = (k + m) // q
    planes = q ** t
    lost = set(range(k, k + m)) if what == "encode" else set(range(q))         # nodes whose uncoupled sub-chunks the k+m code calculates
    count = collections.Counter()
    for z in range(planes):
        digit = [z // q ** (t - 1 - i) % q for i in range(t)]
        if what == "repair" and digit[0] != 0:                                 # chunk 0 is repaired from a part of the planes
            continue
        count[k, m, ",".join(map(str, sorted(lost)))] += 1
        for y in range(t):
            for x in range(q):
                node, partner = y * q + x, y * q + digit[y]
                if x == digit[y]:
                    continue
                if what == "repair":
                    count[2, 2, U_FROM_C if node not in lost else BOTH_OF_ONE] += 1
                elif node not in lost:
                    if digit[y] < x or partner in lost:
                        count[2, 2, U_FROM_C] += 1
                elif partner not in lost:
                    count[2, 2, BOTH_OF_ONE if digit[y] <= x else BOTH_OF_OTHER] += 1
                elif digit[y] < x:
                    count[2, 2, C_FROM_U] += 1
    return planes, count


def shapes():
    """(k, m, erased, bytes) of all these calls"""
    out = []
    for k, m, d, chunk in CODES:
        for what in ("encode", "repair"):
            planes, count = calls(what, k, m, d)
            out += [(*c, chunk // planes) for c in count]
    return list(dict.fromkeys(out))


if __name__ == "__main__":
    for k, m, d, chunk in CODES:
        for what in ("encode", "repair"):
            planes, count = calls(what, k, m, d)
            print(f"{k}+{m}, d = {d}, {what}: {planes} sub-chunks of {chunk // planes} bytes, calls {dict(count)}")
