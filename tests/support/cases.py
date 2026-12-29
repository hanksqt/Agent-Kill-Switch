"""Cases just inside and just outside of the limits in Section 3, for more than one test."""

# Public keys whose point has a small order. For them anybody can make signatures, without a private
# key. The numbers are y, followed by the bit for x. The third one satisfies d*y^4 + 2*y^2 = 1.
_P = 2**255 - 19
_Y = 2707385501144840649318225287225658788936804267575313519463743609750303402022
WEAK_KEYS = [
    (y + x * 2**255).to_bytes(32, "little")
    for y in (0, 1, _Y, _P - _Y, _P - 1, _P, _P + 1)
    for x in (0, 1)
]
