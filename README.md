# Introduction
This is a port of MC Edit, developed around editing worlds for Minecraft Beta 1.7.3

Other pre-anvil worlds may or may not work, I have not tested worlds outside Minecraft beta 1.7.3 and do not plan to.

This ports the original python2 application, build 0.1.5, to python3 and modern libraries

This port was developed around being a fully stand alone application for modifying existing Minecraft worlds.
It intentionally does not interface with the vanilla Minecraft install, jars, or resources. I highly recommend
against using the vanilla launcher when playing old versions of the game. Prism launcher is my go to as of the
date of writing this readme file.


# Installing

To install zMCEdit-b173:
1. Download the executable for your os
2. Place the executable where you want to install it
3. Run the executable
4. There should be no other setup required

Alternatively, you can install python and all dependencies, and run `python mcedit.py` to start the application

The build script is in python, you should be able to build the executable if you have python installed and can run from source.

My testing primarily has been on Linux, and this port was primarily built around being runnable on Linux without having to manage a python environment.

I've done surface level testing on Windows 10, it seems to work just as well.

I will not attempt to make a build for Mac, though it's python, in theory it should be straight forward, if you want to try.
In places with os specific handling, I have placed minimal implementations where Mac would go.
It's worth noting that I have not tested any aspect of this port on Mac, there could be issues specific to Mac.
I have no plans to support and or make fixes for Mac.


# Building from source

To build from source
1. Ensure you have python3 installed
    - This port was built with python 3.12.3 as if this commit
    - More recent versions may or may not also work
    - I had issues trying to use 3.14 on Windows
2. Clone this repo
3. Run `python3 install.py`
4. This creates a virtual environment
5. Then installs all python dependencies via pip
6. Then builds the Cython nbt module
7. Then builds an executable via pyinstaller
8. The dist directory should contain the stand alone executable

If any of these steps are already done, the single `install.py` script should skip over the unnecessary steps.

The executable is built using pyinstaller, which means it will be very large relative to what this application does, as it includes effectively a python runtime.
This is an intentional trade off so that the application can be stand alone and not require a python environment to run. 


# Custom Filters
Filters are the same as the original MC Edit, effectively minimal plugins for the level editor.
They are custom arbitrary code, and are designed for use in implementing custom behavior without having to modify the MC Edit source.
Filters are py files that the application directly runs.

To add custom filters, configure the user directory for filters from the application.

This can be done from the main menu or the level editor menu while holding ctrl.

Select the "Choose Filters Folder" button and select a folder from the prompt, this is where custom filters will be loaded from.

The "Open Filters Folder" button will also open the selected folder, place custom filters here.

The Filter tool in the editor has additional options. Select the "Show File Controls" option to show additional options
1. Reload Filters: reload the filters directory. Run this when you've manually changed a filter to tell MC Edit to use the updated version
2. Template: Prompts to save a stub py file in the filters directory. This filter shows example input options and the entry function for running a filter
3. Guide: Opens a demo file with more in depth detail about how to implement a filter
4. Visibility: Pops up a table for hiding filters that you don't want in the list


# Removed Features

Many features of the original MC Edit application have been removed and or modified for this non-exhaustive list of reasons
- The feature doesn't exist in beta 1.7.3 i.e. creative mode
- For the sake of simpler development

Some of the features removed
- No support for Anvil format worlds, i.e. worlds with a 256 block height limit
- No pocket edition support
- No inf dev support
- No generating worlds based on jars
- Removed blocks and items that do not exist in Minecraft Beta 1.7.3

Maybe one day I'll port the last release of MC Edit, or make another fork of this port to allow it to modify Anvil worlds. Probably not though, unless I decide I want to make another map in 1.2.5

# Command Line Arguments
Run the program with `-h` to print all valid arguments