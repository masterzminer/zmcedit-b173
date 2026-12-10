from __future__ import annotations

"""Copyright (c) 2010-2012 David Rio Vierra

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE."""

import os

from OpenGL.GL import *
from pygame.locals import *

import pygame
import numpy as np

from glutils import gl

from .select import SelectionOperation

from pymclevel.box import BoundingBox
from pymclevel.infiniteworld import MCBetaLevel
from pymclevel.schematic import MCSchematic
from pymclevel.mclevel import fromFile
from pymclevel.material import materials

from config import LastDir, Keys, CloneToolSettings, ImportToolSettings
from config_classes import Setting
import log
import operator
import mcplatform

from renderer import PreviewRenderer
from depths import DepthOffset

from mceutils import setWindowCaption, showProgress, drawFace, alertException

from editortools.toolbasics import EditorTool, NudgeButton, Operation, ToolOptions

from albow.controls import Button, Label, CheckBox
from albow.layout import Row, Column
from albow.root import Panel
from albow.widget import Widget
from albow.fields import IntField, FloatField
from albow.dialogs import alert


class _CloneSettings:
    copy_air: Setting
    copy_water: Setting
    chunk_align: Setting
    repeat_count: Setting
    scale_factor: Setting
    offset: Setting
    reset_input_on_use: Setting

class CoordsInput(Widget):
    is_gl_container = True

    def __init__(self, tool: AbstractCloneTool):
        Widget.__init__(self)
        self.settings = tool.settings

        self.nudgeButton = NudgeButton()
        self.nudgeButton.nudge = self._nudge

        self.resetButton = Button("Reset", tool._reset_clone_settings)

        class OffsetRef:
            def __init__(o_self, c):
                o_self.c = c
            def get(o_self):
                return self.settings.offset.get()[o_self.c]
            def set(o_self, v):
                new = {**self.settings.offset.get()}
                new[o_self.c] = v
                self.settings.offset.set(new)

        self.xField = IntField(ref=OffsetRef("x"))
        self.yField = IntField(ref=OffsetRef("y"))
        self.zField = IntField(ref=OffsetRef("z"))

        for field in (self.xField, self.yField, self.zField):
            field.enter_passes = False

        offsetCol = Column((self.xField, self.yField, self.zField))

        nudgeOffsetRow = Row((offsetCol, Column((self.nudgeButton, self.resetButton))))

        self.add(nudgeOffsetRow)
        self.shrink_wrap()

    def _nudge(self, nudge):
        self.nudge(nudge)

    def nudge(self, nudge):
        # nudge is a 3-tuple where one of the elements is -1 or 1, and the others are 0.
        pass


class BlockCopyOperation(Operation):
    def __init__(self, editor, sourceLevel, sourceBox, destLevel, destPoint, settings: _CloneSettings):
        self.editor = editor
        self.sourceLevel = sourceLevel
        self.sourceBox = sourceBox
        self.destLevel = destLevel
        self.destPoint = destPoint
        self.settings: _CloneSettings = settings
        self.sourceBox, self.destPoint = self.destLevel.adjustCopyParameters(self.sourceLevel, self.sourceBox, self.destPoint)

    def dirtyBox(self):
        return BoundingBox(self.destPoint, self.sourceBox.size)

    def name(self):
        return "Copy {0} blocks".format(self.sourceBox.volume)

    def recordUndo(self):
        self.undoSchematic = self.extractUndoSchematicFrom(self.destLevel, BoundingBox(self.destPoint, self.sourceBox.size))

    def perform(self, recordUndo=True):
        if recordUndo:
            self.recordUndo()

        blocksToCopy = None
        if not (self.settings.copy_air.v and self.settings.copy_water.v):
            blocksToCopy = list(range(256))
            if not self.settings.copy_air.v:
                blocksToCopy.remove(0)
            if not self.settings.copy_water.v:
                blocksToCopy.remove(8)
            if not self.settings.copy_water.v:
                blocksToCopy.remove(9)

        with setWindowCaption("Copying - "):
            i = self.destLevel.copyBlocksFromIter(self.sourceLevel, self.sourceBox, self.destPoint, blocksToCopy, create=self.settings.create_chunks.v)
            showProgress("Copying {0:n} blocks...".format(self.sourceBox.volume), i)

    def undo(self):
        if self.undoSchematic:
            self.destLevel.removeEntitiesInBox(BoundingBox(self.destPoint, self.sourceBox.size))
            self.destLevel.removeTileEntitiesInBox(BoundingBox(self.destPoint, self.sourceBox.size))

            with setWindowCaption("Undoing - "):
                i = self.destLevel.copyBlocksFromIter(self.undoSchematic, BoundingBox((0, 0, 0), self.sourceBox.size), self.destPoint, create=True)
                showProgress("Copying {0:n} blocks...".format(self.sourceBox.volume), i)

    def bufferSize(self):
        return self.undoSchematic.compressedSize()


class CloneOperation(Operation):
    def __init__(self, tool, editor, sourceLevel, sourceBox, originSourceBox, destLevel, destPoint, settings: _CloneSettings):
        self.settings = settings
        self.blockCopyOps = []
        dirtyBoxes = []
        if settings.repeat_count.v > 1:
            delta = list(map(operator.sub, destPoint, tool.repeating_selection_origin()))
        else:
            delta = (0, 0, 0)

        for i in range(settings.repeat_count.v):
            op = BlockCopyOperation(editor, sourceLevel, sourceBox, destLevel, destPoint, settings)
            dirty = op.dirtyBox()

            # bounds check - xxx move to BoundingBox
            if dirty.miny >= destLevel.Height or dirty.maxy < 0:
                continue
            if destLevel.Width != 0:
                if dirty.minx >= destLevel.Width or dirty.maxx < 0:
                    continue
                if dirty.minz >= destLevel.Length or dirty.maxz < 0:
                    continue

            dirtyBoxes.append(dirty)
            self.blockCopyOps.append(op)

            destPoint = list(map(operator.add, delta, destPoint))

        if len(dirtyBoxes):
            def enclosingBox(dirtyBoxes):
                minx = min([x.minx for x in dirtyBoxes])
                miny = min([x.miny for x in dirtyBoxes])
                minz = min([x.minz for x in dirtyBoxes])

                maxx = max([x.maxx for x in dirtyBoxes])
                maxy = max([x.maxy for x in dirtyBoxes])
                maxz = max([x.maxz for x in dirtyBoxes])

                origin = (minx, miny, minz)
                maximum = (maxx, maxy, maxz)

                return BoundingBox(origin, list(map(operator.sub, maximum, origin)))

            self._dirtyBox = enclosingBox(dirtyBoxes)

            if settings.repeat_count.v > 1 and self.selectOriginalAfterRepeat:
                dirtyBoxes.append(originSourceBox)

            dirty = enclosingBox(dirtyBoxes)
            points = (dirty.origin, [x - 1 for x in dirty.maximum])

            self.selectionOps = [SelectionOperation(editor.selectionTool, points)]

        else:
            self._dirtyBox = None
            self.selectionOps = []

    selectOriginalAfterRepeat = True

    def dirtyBox(self):
        return self._dirtyBox

    def perform(self, recordUndo=True):
        if recordUndo:
            [i.recordUndo() for i in self.blockCopyOps]
        [i.perform(False) for i in self.blockCopyOps]
        [i.perform(recordUndo) for i in self.selectionOps]

    def undo(self):
        [i.undo() for i in self.blockCopyOps]
        [i.undo() for i in self.selectionOps]


class CloneToolPanel(Panel):

    def transformEnable(self):
        return not isinstance(self.tool.level, MCBetaLevel)

    def __init__(self, tool):
        settings = tool.settings

        Panel.__init__(self)
        self.tool = tool

        rotateRow = Row((
            Label(Keys.rotate.v.upper()), Button("Rotate", width=80, action=tool.rotate, enable=self.transformEnable),
        ))

        rollRow = Row((
            Label(Keys.roll.v.upper()), Button("Roll", width=80, action=tool.roll, enable=self.transformEnable),
        ))

        flipRow = Row((
            Label(Keys.flip.v.upper()), Button("Flip", width=80, action=tool.flip, enable=self.transformEnable),
        ))

        mirrorRow = Row((
            Label(Keys.mirror.v.upper()), Button("Mirror", width=80, action=tool.mirror, enable=self.transformEnable),
        ))

        alignRow = Row((
            CheckBox(ref=settings.chunk_align), Label("Chunk Align")
        ))

        self.offsetInput = CoordsInput(tool)
        self.offsetInput.nudgeButton.bg_color = tool.color
        self.offsetInput.nudge = tool.nudge

        repeatField = IntField(ref=settings.repeat_count)
        repeatField.min = 1
        repeatField.max = 50

        repeatRow = Row((
            Label("Repeat"), repeatField
        ))
        self.repeatField = repeatField

        scaleField = FloatField(ref=settings.scale_factor)
        scaleField.min = 0.125
        scaleField.max = 8
        dv = scaleField.decrease_value
        iv = scaleField.increase_value

        def scaleFieldDecrease():
            if scaleField.value > 1 / 8.0 and scaleField.value <= 1.0:
                scaleField.value *= 0.5
            else:
                dv()

        def scaleFieldIncrease():
            if scaleField.value < 1.0:
                scaleField.value *= 2.0
            else:
                iv()

        scaleField.decrease_value = scaleFieldDecrease
        scaleField.increase_value = scaleFieldIncrease

        scaleRow = Row((
            Label("Scale Factor"), scaleField
        ))

        self.scaleField = scaleField

        self.copyAirCheckBox = CheckBox(ref=settings.copy_air)
        self.copyAirLabel = Label("Copy Air")
        self.copyAirLabel.mouse_down = self.copyAirCheckBox.mouse_down
        self.copyAirLabel.tooltipText = f"Shortcut: ALT-{Keys.tool_option_1}"
        self.copyAirCheckBox.tooltipText = self.copyAirLabel.tooltipText

        copyAirRow = Row((self.copyAirCheckBox, self.copyAirLabel))

        self.copyWaterCheckBox = CheckBox(ref=settings.copy_water)
        self.copyWaterLabel = Label("Copy Water")
        self.copyWaterLabel.mouse_down = self.copyWaterCheckBox.mouse_down
        self.copyWaterLabel.tooltipText = f"Shortcut: ALT-{Keys.tool_option_3}"
        self.copyWaterCheckBox.tooltipText = self.copyWaterLabel.tooltipText

        copyWaterRow = Row((self.copyWaterCheckBox, self.copyWaterLabel))

        self.performButton = Button("Clone", width=100, align="c")
        self.performButton.tooltipText = f"Shortcut: {Keys.confirm_construction.v.upper()}"
        self.performButton.action = tool.confirm
        self.performButton.enable = lambda: (tool.destPoint is not None)
        col = Column((rotateRow, rollRow, flipRow, mirrorRow, alignRow, self.offsetInput, repeatRow, scaleRow, copyAirRow, copyWaterRow, self.performButton))

        self.add(col)
        self.anchor = "lwh"

        self.shrink_wrap()


class CloneToolOptions(ToolOptions):
    def __init__(self, tool, settings: _CloneSettings):
        Panel.__init__(self)
        self.tool = tool

        auto_place_row = self.checkbox(settings.place_immediately, "Place Immediately", "When the tool is chosen, place the clone at the selection right away")
        create_chunks_row = self.checkbox(settings.create_chunks, "Create Chunks", "When cloning into missing chunks, create new empty chunks")
        select_after_row = self.checkbox(settings.select_tool_after, "Deselect After Clone", "After cloning, clear the current selection and move to the select tool")
        reset_input_on_use_row = self.checkbox(settings.reset_input_on_use, "Reset On Select", "When selecting this tool, reset the main position and size panel settings")

        col = Column((Label(tool.options_name), auto_place_row, create_chunks_row, select_after_row, reset_input_on_use_row, Button("OK", action=self.dismiss)))

        self.add(col)
        self.shrink_wrap()

    def checkbox(self, setting, label_text, tooltip_text):
        box = CheckBox(ref=setting)
        lab = Label(label_text)
        lab.mouse_down = box.mouse_down
        lab.tooltipText = box.tooltipText = tooltip_text
        return Row((box, lab))


class AbstractCloneTool(EditorTool):
    surfaceBuild = True
    toolIconName = "clone"
    options_name = "Clone"
    tooltipText = "Clone\nRight-click for options"
    level = None

    def align_dest_point_to_chunk(self):
        if self.destPoint is None:
            return
        
        x, y, z = self.destPoint
        self.destPoint = (x >> 4) << 4, y, (z >> 4) << 4

    color = (0.3, 1.0, 0.3, 0.19)

    def __init__(self, settings, editor):
        self.settings = settings

        # Dumb hack, should split the CloneTool functionality into proper classes
        # If settings isn't given, just don't setup the observers, but still use the clone settings
        if self.settings is not None:
            observer_name = f"{self.__class__}clone"
            def chunk_align_change(v):
                if v: self.align_dest_point_to_chunk()
            self.settings.chunk_align.add_observer(chunk_align_change, observer_name)
            self.settings.scale_factor.add_observer(lambda v: self.rescaleLevel(), observer_name)
            self.settings.offset.add_observer(lambda v: self.setupPreview(), observer_name)
        else:
            self.settings = CloneToolSettings
        
        self.rotation = 0

        EditorTool.__init__(self, editor)
        self.previewRenderer = None
        self.hidePanel()
        self.destPoint = None

        self.optionsPanel = CloneToolOptions(self, self.settings)


    def all_tool_icons(self):
        return ["clone"]

    @property
    def statusText(self):
        if self.destPoint == None:
            return "Click to set this item down."
        if self.draggingFace is not None:
            return "Mousewheel to move along the third axis. Hold SHIFT to only move along one axis."

        return f"Click and drag to reposition the item. Double-click to pick it up. Click Clone or press {Keys.confirm_construction.v.upper()} to confirm."

    def quickNudge(self, nudge):
        return list(map(int.__mul__, nudge, self.selectionBox().size))

    def nudge(self, nudge):
        if self.destPoint is None:
            if self.selectionBox() is None:
                return
            self.destPoint = self.selectionBox().origin

        if self.settings.chunk_align.v:
            x, y, z = nudge
            nudge = x << 4, y, z << 4

        if pygame.key.get_mods() & KMOD_SHIFT:
            nudge = self.quickNudge(nudge)

        self.destPoint = list(map(lambda a, b: a + b, self.destPoint, nudge))
        self.updateOffsets()

    def selectionChanged(self):
        if self.selectionBox() is not None:
            self.updateSchematic()
            self.updateOffsets()

    def updateOffsets(self):
        if self.panel and self.destPoint is not None:
            origin = self.selectionBox().origin
            self.settings.offset.set({
                "x": self.destPoint[0] - origin[0],
                "y": self.destPoint[1] - origin[1],
                "z": self.destPoint[2] - origin[2],
            })

    def offsetChanged(self):
        if self.panel is None:
            return
        
        box = self.selectionBox()
        if box is None:
            return

        offset = self.settings.offset.v
        delta = (offset["x"], offset["y"], offset["z"])
        self.destPoint = list(map(operator.add, box.origin, delta))

    def toolEnabled(self):
        return not (self.selectionBox() is None)

    def cancel(self):

        self.discardPreviewer()
        self.hidePanel()

        self.destPoint = None
        self.level = None
        self.originalLevel = None

    def toolReselected(self):
        self.pickUp()

    def safeToolDistance(self):
        return np.sqrt(sum([self.level.Width ** 2, self.level.Height ** 2, self.level.Length ** 2]))

    def toolSelected(self):
        box = self.selectionBox()
        if box is None:
            self.editor.toolbar.selectTool(-1)
            return
        
        self.rotation = 0

        if self.settings.place_immediately.v:
            self.destPoint = list(box.origin)
        else:
            self.destPoint = None

        self.updateSchematic()
        self.cloneCameraDistance = max(self.cloneCameraDistance, self.safeToolDistance())
        self.showPanel()
        self.offsetChanged()

        if self.settings.reset_input_on_use.v:
            self._reset_clone_settings()

    def _reset_clone_settings(self):
        self.settings.scale_factor.set(1)
        self.settings.repeat_count.set(1)
        self._reset_clone_offset()

    def _reset_clone_offset(self):
        self.settings.offset.set({"x": 0, "y": 0, "z": 0})

        box = self.selectionBox()
        if box != None:
            self.destPoint = list(box.origin)
        
        if self.settings.chunk_align.v:
            self.align_dest_point_to_chunk()

    cloneCameraDistance = 0

    @property
    def cameraDistance(self):
        return self.cloneCameraDistance
    
    @alertException
    def rescaleLevel(self):
        factor = self.settings.scale_factor.v

        if factor == 1:
            self.level = self.originalLevel
            self.setupPreview()
            return

        old_shape = self.originalLevel.Blocks.shape
        blocks = self.originalLevel.Blocks
        data = self.originalLevel.Data

        if factor < 1.0:
            roundedShape = [int(int(x * factor) / factor) for x in old_shape]
            roundedSlices = tuple([slice(0, x) for x in roundedShape])
            blocks = blocks[roundedSlices]
            data = data[roundedSlices]
        else:
            roundedShape = old_shape

        new_shape = [int(x * factor) for x in old_shape]
        xyz_shape = new_shape[0], new_shape[2], new_shape[1]
        new_level = MCSchematic(xyz_shape)

        src_grid = np.mgrid[0:roundedShape[0]:1.0 / factor, 0:roundedShape[1]:1.0 / factor, 0:roundedShape[2]:1.0 / factor].astype('uint')
        dst_grid = np.mgrid[0:new_shape[0], 0:new_shape[1], 0:new_shape[2]].astype('uint')
        src_grid = src_grid[tuple(map(slice, dst_grid.shape))]
        dst_grid = dst_grid[tuple(map(slice, src_grid.shape))]

        def copyArray(dest, src):
            dest[dst_grid[0], dst_grid[1], dst_grid[2]] = src[src_grid[0], src_grid[1], src_grid[2]]

        copyArray(new_level.Blocks, blocks)
        copyArray(new_level.Data, data)

        self.level = new_level
        self.setupPreview()

    @alertException
    def updateSchematic(self):
        # extract blocks
        with setWindowCaption("COPYING - "):
            self.editor.freezeStatus("Copying to clone buffer...")
            box = self.selectionBox()
            self.level = self.editor.level.extractSchematic(box)
            self.originalLevel = self.level
            self.rescaleLevel()
            self.setupPreview()

    def showPanel(self):
        if self.panel:
            self.panel.set_parent(None)

        self.panel = CloneToolPanel(self)

        self.panel.centery = self.editor.centery
        self.panel.left = self.editor.left
        self.editor.add(self.panel)

    def setupPreview(self, alpha=1.0):
        self.discardPreviewer()
        if self.level:
            self.previewRenderer = PreviewRenderer(self.level, alpha)
            self.previewRenderer.position = self.editor.renderer.position
            self.editor.addWorker(self.previewRenderer)
        else:
            self.editor.toolbar.selectTool(0)

    @property
    def canRotateLevel(self):
        return not isinstance(self.level, (MCBetaLevel))

    def rotatedSelectionSize(self):
        if self.canRotateLevel:
            sizes = self.level.Blocks.shape
            return sizes[0], sizes[2], sizes[1]
        else:
            return self.level.size

    def getBlockAt(self):
        return None  # use level's blockAt

    def getReticleOrigin(self):
        # returns a new origin for the current selection, where the old origin is at the new selection's center.
        pos, direction = self.editor.blockFaceUnderCursor

        lev = self.editor.level
        size = self.rotatedSelectionSize()
        if not size:
            return
        if size[1] >= self.editor.level.Height:
            direction = (0, 1, 0)  # always use the upward face whenever we're splicing full-height pieces, to avoid "jitter"

        if any(direction) and pos[1] >= 0:
            x, y, z = list(map(lambda p, s, d: p - s // 2 + s * d // 2 + (d > 0), pos, size, direction))
        else:
            x, y, z = list(map(lambda p, s: p - s // 2, pos, size))

        if self.settings.chunk_align.v:
            x = x & ~0xf
            z = z & ~0xf

        sy = size[1]
        if sy > lev.Height:  # don't snap really tall stuff to the height
            return x, y, z

        if y + sy > lev.Height:
            y = lev.Height - sy
        if y < 0:
            y = 0

        if not isinstance(lev, MCBetaLevel):
            sx = size[0]
            if x + sx > lev.Width:
                x = lev.Width - sx
            if x < 0:
                x = 0

            sz = size[2]
            if z + sz > lev.Length:
                z = lev.Length - sz
            if z < 0:
                z = 0

        return x, y, z

    def getReticleBox(self):

        pos = self.getReticleOrigin()
        sizes = self.rotatedSelectionSize()

        if None is sizes:
            return

        return BoundingBox(pos, sizes)

    def getDestBox(self):
        selectionSize = self.rotatedSelectionSize()
        return BoundingBox(self.destPoint, selectionSize)

    def drawTerrainReticle(self):
        if self.level is None:
            return

        if self.destPoint != None:
            destPoint = self.destPoint
            if self.draggingFace is not None:
                destPoint = self.draggingOrigin()

            self.drawTerrainPreview(destPoint)
        else:
            self.drawTerrainPreview(self.getReticleBox().origin)

    draggingColor = (0.77, 1.0, 0.55, 0.05)

    def drawToolReticle(self):

        if self.level is None:
            return

        glPolygonOffset(DepthOffset.CloneMarkers, DepthOffset.CloneMarkers)

        color = self.color
        if self.destPoint is not None:
            alpha = np.sin((self.editor.frameStartTime.second + self.editor.frameStartTime.microsecond / 1000000) * 3.14) * 0.124 + 0.25
            color = (self.color[0], self.color[1], self.color[2], 0.06)
            box = self.getDestBox()
            if self.draggingFace is not None:
                box.origin = self.draggingOrigin()
                guideBox = BoundingBox(box)
                for i in range(3):
                    if i == self.draggingFace >> 1:
                        continue
                    guideBox._origin[i] -= 1000
                    guideBox._size[i] += 2000

                color = self.draggingColor
                glColor(1.0, 1.0, 1.0, 0.33)
                with gl.glEnable(GL_BLEND, GL_TEXTURE_2D, GL_DEPTH_TEST):
                    self.editor.sixteenBlockTex.bind()
                    drawFace(guideBox, self.draggingFace ^ 1)
        else:
            box = self.getReticleBox()
            if box is None:
                return
        self.drawRepeatedCube(box, color)

        glPolygonOffset(DepthOffset.CloneReticle, DepthOffset.CloneReticle)
        if self.destPoint:
            box = self.getDestBox()
            if self.draggingFace is not None:
                face = self.draggingFace
                box.origin = self.draggingOrigin()
            face, point = self.boxFaceUnderCursor(box)
            if face is not None:
                glEnable(GL_BLEND)
                glDisable(GL_DEPTH_TEST)

                glColor(*self.color)
                drawFace(box, face)
                glDisable(GL_BLEND)
                glEnable(GL_DEPTH_TEST)

    def drawRepeatedCube(self, box, color):
        # draw several cubes according to the repeat count
        delta = list(map(operator.sub, box.origin, self.selectionBox().origin))

        for i in range(self.settings.repeat_count.v):
            self.editor.drawConstructionCube(box, color)
            box.origin = list(map(operator.add, box.origin, delta))

    def sourceLevel(self):
        return self.level

    @alertException
    def rotate(self, amount=1):
        if self.canRotateLevel:
            self.rotation += amount
            self.rotation &= 0x3
            for i in range(amount & 0x3):
                self.level.rotateLeft()

            self.previewRenderer.level = self.level

    @alertException
    def roll(self, amount=1):
        if self.canRotateLevel:
            for i in range(amount & 0x3):
                self.level.roll()

            self.previewRenderer.level = self.level

    @alertException
    def flip(self, amount=1):
        if self.canRotateLevel:
            for i in range(amount & 0x1):
                self.level.flipVertical()

            self.previewRenderer.level = self.level

    @alertException
    def mirror(self):
        if self.canRotateLevel:
            yaw = int(self.editor.mainViewport.yaw) % 360
            if (yaw >= 45 and yaw < 135) or (yaw > 225 and yaw <= 315):
                self.level.flipEastWest()
            else:
                self.level.flipNorthSouth()

            self.previewRenderer.level = self.level

    def option1(self):
        self.settings.copy_air.invert()

    def option2(self):
        self.settings.copy_water.invert()

    draggingFace = None
    draggingStartPoint = None

    def draggingOrigin(self):
        p = self._draggingOrigin()
        return p

    def _draggingOrigin(self):
        dragPos = list(map(int, list(map(np.floor, self.positionOnDraggingPlane()))))
        delta = list(map(lambda s, e: e - int(np.floor(s)), self.draggingStartPoint, dragPos))

        if pygame.key.get_mods() & KMOD_SHIFT:
            ad = list(map(abs, delta))
            mid_x = ad.index(max(ad))
            d = [0, 0, 0]
            d[mid_x] = delta[mid_x]
            dragY = self.draggingFace >> 1
            d[dragY] = delta[dragY]
            delta = d

        p = list(map(lambda a, b: a + b, delta, self.destPoint))
        if self.settings.chunk_align.v:
            p = [i // 16 * 16 for i in p]
        return p

    def positionOnDraggingPlane(self):
        pos = self.editor.mainViewport.cameraPosition
        dim = self.draggingFace >> 1

        distance = self.draggingStartPoint[dim] - pos[dim]
        distance += self.draggingY

        mouseVector = self.editor.mainViewport.mouseVector
        scale = distance / (mouseVector[dim] or 1)
        point = list(map(lambda a, b: a * scale + b, mouseVector, pos))
        return point

    draggingY = 0

    @alertException
    def mouseDown(self, evt, pos, direction):
        box = self.selectionBox()
        if not box:
            return
        self.draggingY = 0

        if self.destPoint is not None:
            if evt.num_clicks == 2:
                self.pickUp()
                return

            face, point = self.boxFaceUnderCursor(self.getDestBox())
            if face is not None:
                self.draggingFace = face
                self.draggingStartPoint = point

        else:
            self.destPoint = self.getReticleOrigin()

            if self.panel and self.destPoint is not None:
                self.settings.offset.set({
                    "x": self.destPoint[0] - box.origin[0],
                    "y": self.destPoint[1] - box.origin[1],
                    "z": self.destPoint[2] - box.origin[2],
                })

            log.trace("Destination: ", self.destPoint)

    @alertException
    def mouseUp(self, evt, pos, direction):
        if self.draggingFace is not None:
            self.destPoint = self.draggingOrigin()

        self.draggingFace = None
        self.draggingStartPoint = None

    def increaseToolReach(self):
        if self.draggingFace is not None:
            d = (1, -1)[self.draggingFace & 1]
            if self.draggingFace >> 1 != 1:  # xxxxx y
                d = -d
            self.draggingY += d
            x, y, z = self.editor.mainViewport.cameraPosition
            pos = [x, y, z]
            pos[self.draggingFace >> 1] += d
            self.editor.mainViewport.cameraPosition = tuple(pos)

        else:
            self.cloneCameraDistance = self.editor._incrementReach(self.cloneCameraDistance)
        return True

    def decreaseToolReach(self):
        if self.draggingFace is not None:
            d = (1, -1)[self.draggingFace & 1]
            if self.draggingFace >> 1 != 1:  # xxxxx y
                d = -d

            self.draggingY -= d
            x, y, z = self.editor.mainViewport.cameraPosition
            pos = [x, y, z]
            pos[self.draggingFace >> 1] -= d
            self.editor.mainViewport.cameraPosition = tuple(pos)

        else:
            self.cloneCameraDistance = self.editor._decrementReach(self.cloneCameraDistance)
        return True

    def resetToolReach(self):
        if self.draggingFace is not None:
            x, y, z = self.editor.mainViewport.cameraPosition
            pos = [x, y, z]
            pos[self.draggingFace >> 1] += (1, -1)[self.draggingFace & 1] * -self.draggingY
            self.editor.mainViewport.cameraPosition = tuple(pos)
            self.draggingY = 0

        else:
            self.cloneCameraDistance = max(self.editor.defaultCameraToolDistance, self.safeToolDistance())

        return True

    def pickUp(self):
        if self.destPoint == None:
            return

        box = self.selectionBox()

        # pick up the object. reset the tool distance to the object's distance from the camera
        d = list(map(lambda a, b, c: abs(a - b - c / 2), self.editor.mainViewport.cameraPosition, self.destPoint, box.size))
        self.cloneCameraDistance = np.sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2])
        self.destPoint = None
        log.trace("Picked up")

    @alertException
    def confirm(self):
        destPoint = self.destPoint
        if destPoint is None:
            return

        sourceLevel = self.sourceLevel()
        sourceBox = sourceLevel.bounds

        destLevel = self.editor.level
        destVolume = BoundingBox(destPoint, sourceBox.size).volume

        op = CloneOperation(tool=self,
                            editor=self.editor,
                            sourceLevel=sourceLevel,
                            sourceBox=sourceBox,
                            originSourceBox=self.selectionBox(),
                            destLevel=destLevel,
                            destPoint=self.destPoint,
                            settings=self.settings
        )

        with setWindowCaption("COPYING - "):
            self.editor.freezeStatus("Copying %0.1f million blocks" % (float(destVolume) / 1048576.,))
            self.performWithRetry(op)

        self.editor.addUnsavedEdit()

        self.editor.addOperation(op)

        dirtyBox = op.dirtyBox()
        if dirtyBox:
            self.editor.invalidateBox(dirtyBox)
        self.editor.renderer.invalidateChunkMarkers()

        self.editor.currentOperation = None

        if self.settings.select_tool_after.v:
            self.destPoint = None
            self.level = None
            self.editor.toolbar.selectTool(0)

        else:
            box = self.selectionBox()
            self.level = self.editor.level.extractSchematic(box)
            self.destPoint = list(box.origin)
            self.updateSchematic()
            self.cloneCameraDistance = max(self.cloneCameraDistance, self.safeToolDistance())

    def repeating_selection_origin(self):
        return self.editor.toolbar.tools[0].selectionBox().origin

    def discardPreviewer(self):
        if self.previewRenderer is None:
            return
        self.previewRenderer.stopWork()
        self.previewRenderer.discardAllChunks()
        self.editor.removeWorker(self.previewRenderer)
        self.previewRenderer = None


class CloneTool(AbstractCloneTool):
    options_name = "Clone Options"

    def __init__(self, editor):
        super().__init__(CloneToolSettings, editor)


class ConstructionTool(AbstractCloneTool):
    options_name = "Import/Paste Options"

    surfaceBuild = True
    toolIconName = "crane"
    tooltipText = "Import\nRight-click for options"

    def toolEnabled(self):
        return True

    def selectionChanged(self):
        pass

    def updateSchematic(self):
        pass

    def quickNudge(self, nudge):
        return [x * 8 for x in nudge]

    def __init__(self, editor):
        super().__init__(ImportToolSettings, editor)
        self.level = None
        self.originalLevel = None

        self.placed_pos = None

    def all_tool_icons(self):
        return ["crane"]

    @property
    def statusText(self):
        if self.destPoint == None:
            return "Click to set this item down."

        return f"Click and drag to reposition the item. Double-click to pick it up. Click Import or press {Keys.confirm_construction.v.upper()} to confirm."

    def showPanel(self):
        AbstractCloneTool.showPanel(self)
        self.panel.performButton.text = "Import"

    def toolReselected(self):
        self.toolSelected()

    def createTestBoard(self, anyBlock=True):
        if anyBlock:
            allBlocks = [materials[a, b] for a in range(256) for b in range(16)]
            blockWidth = 64
        else:
            allBlocks = materials.allBlocks
            blockWidth = 16
        blockCount = len(allBlocks)

        width = blockWidth * 3 + 1
        rows = blockCount // blockWidth + 1
        length = rows * 3 + 1
        height = 3

        schematic = MCSchematic((width, height, length))
        schematic.Blocks[:, :, 0] = 1

        for i, block in enumerate(allBlocks):
            col = (i % blockWidth) * 3 + 1
            row = (i // blockWidth) * 3
            schematic.Blocks[col:col + 2, row:row + 2, 2] = block.ID
            schematic.Data[col:col + 2, row:row + 2, 2] = block.blockData

        return schematic

    def toolSelected(self):
        if self.settings.reset_input_on_use.v:
            self._reset_clone_settings()
        
        self._reset_clone_offset()
        self.editor.mouseLookOff()

        mods = pygame.key.get_mods()
        if mods & KMOD_ALT and mods & KMOD_SHIFT:
            self.loadLevel(self.createTestBoard())
            return

        self.editor.mouseLookOff()

        clipFilename = mcplatform.askOpenFile(LastDir.schematic, 'Import a schematic...')
        if clipFilename:
            self.loadSchematic(clipFilename)

        log.trace("Canceled")
        if self.level is None:
            log.trace("No level selected")

            self.editor.toolbar.selectTool(-1)


    originalLevelSize = (0, 0, 0)

    def loadSchematic(self, filename):
        """ actually loads a schematic or a level """
        try:
            level = fromFile(filename)
            self.loadLevel(level)
        except Exception as e:
            log.error(f"Unable to import file {filename}")

            if filename:
                alert("I don't know how to import this file: {0}.\n\nError: {1!r}".format(os.path.basename(filename), e))

            return

    @alertException
    def loadLevel(self, level):
        if level:
            self.level = level
            self.originalLevel = level
            self.placed_pos = self.getReticleOrigin()
            self.destPoint = None

            self.editor.currentTool = self  # because save window triggers loseFocus, which triggers tool.cancel

            self.cloneCameraDistance = self.safeToolDistance()

            self.setupPreview()
            self.originalLevelSize = (self.level.Width, self.level.Height, self.level.Length)
            self.showPanel()
            self._reset_clone_offset()
            self.destPoint = None
            self.rescaleLevel()
            if self.settings.reset_input_on_use.v:
                self._reset_clone_settings()

            if not self.settings.place_immediately.v:
                self.destPoint = None
            self.setupPreview()

    def selectionSize(self):
        if not self.level:
            return None
        return self.originalLevelSize

    def selectionBox(self):
        if not self.level:
            return None
        return BoundingBox(self.placed_pos, self.selectionSize())

    def sourceLevel(self):
        return self.level

    def mouseDown(self, evt, pos, direction):
        self.placed_pos = self.getReticleOrigin()

        box = self.selectionBox()
        if not box:
            return

        self._reset_clone_offset()
        
        AbstractCloneTool.mouseDown(self, evt, pos, direction)

    def repeating_selection_origin(self):
        return self.placed_pos