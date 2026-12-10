class Face:
    XIncreasing = 0
    XDecreasing = 1
    YIncreasing = 2
    YDecreasing = 3
    ZIncreasing = 4
    ZDecreasing = 5
    Directions = 6

faceDirections = (
    (Face.XIncreasing, (1, 0, 0)),
    (Face.XDecreasing, (-1, 0, 0)),
    (Face.YIncreasing, (0, 1, 0)),
    (Face.YDecreasing, (0, -1, 0)),
    (Face.ZIncreasing, (0, 0, 1)),
    (Face.ZDecreasing, (0, 0, -1))
)
