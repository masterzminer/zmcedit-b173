

from pymclevel.material import materials
from pymclevel.faces import faceDirections, Face

from collections import deque
import datetime
import numpy as np
import log

displayName = "Classic Water Flood"
inputs = (
  ("Makes water in the region flood outwards and downwards, becoming full source blocks in the process. This is similar to Minecraft Classic water.", "label"),
  ("Flood Water", True),
  ("Flood Lava", False),
)


def perform(level, box, options):

    def floodFluid(waterIDs, waterID):
        waterTable = np.zeros(256, dtype='bool')
        waterTable[waterIDs] = True

        coords = []
        for chunk, slices, point in level.getChunkSlices(box):
            water = waterTable[chunk.Blocks[slices]]
            chunk.Data[slices][water] = 0  # source block

            x, z, y = water.nonzero()
            x = x + (point[0] + box.minx)
            z = z + (point[2] + box.minz)
            y = y + (point[1] + box.miny)
            coords.append(np.transpose((x, y, z)))

        log.trace("Stacking coords...")
        coords = np.vstack(tuple(coords))

        def processCoords(coords):
            new_coords = deque()

            for (x, y, z) in coords:
                for _dir, offsets in faceDirections:
                    if _dir == Face.YIncreasing:
                        continue

                    dx, dy, dz = offsets
                    p = (x + dx, y + dy, z + dz)
                    if p not in box:
                        continue

                    nx, ny, nz = p
                    if level.blockAt(nx, ny, nz) == 0:
                        level.setBlockAt(nx, ny, nz, waterID)
                        new_coords.append(p)

            return new_coords

        def spread(coords):
            while len(coords):
                start = datetime.datetime.now()

                num = len(coords)
                log.trace(f"Did {num} coords in ")
                coords = processCoords(coords)
                d = datetime.datetime.now() - start
                log.trace(d)
                yield f"Did {num} coords in {d}"

        level.showProgress("Spreading water...", spread(coords), cancel=True)

    if options["Flood Water"]:
        waterIDs = [materials.WaterActive.ID, materials.Water.ID]
        waterID = materials.Water.ID
        floodFluid(waterIDs, waterID)
    if options["Flood Lava"]:
        lavaIDs = [materials.LavaActive.ID, materials.Lava.ID]
        lavaID = materials.Lava.ID
        floodFluid(lavaIDs, lavaID)
