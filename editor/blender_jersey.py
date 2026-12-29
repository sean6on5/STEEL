"""Runs inside Blender, not in the editor: draws jerseys with the scene of the Jersey Preview Creator.

    blender -b "NHL_Legacy_Jersey Preview Generator.blend" --python blender_jersey.py -- jobs.json

The jobs are a list of {"color", "shine", "folds": .dds files or null, "classic": bool, "size": [w, h], "to": .tga file}.
The scene has a material with a node for each texture, a body for each cut, and switches for the rest.
"""

import json
import sys

import bpy

NODES = {"color": "J_COLOR", "shine": "J_SPEC", "folds": "J_NORMAL"}


def find(nodes, name):
    return next((node for node in nodes if name in (node.name, node.label)), None)


def draw(job):
    scene, material = bpy.context.scene, bpy.data.materials["JERSEY"]
    for what, name in NODES.items():
        picture = bpy.data.images.load(job[what]) if job[what] else None
        if picture and what == "folds":
            picture.colorspace_settings.name = "Non-Color"
        node = find(material.node_tree.nodes, name)
        if node:
            node.image = picture
    # "B" reads the folds the way the PS3 and Xbox 360 games store them.
    find(material.node_tree.nodes, "NORMAL_TYPE").inputs[0].default_value = "B"
    for name, shown in (("JERSEY", not job["classic"]), ("JERSEY_RETRO", job["classic"])):
        bpy.data.collections[name].hide_render = not shown
    wrinkles = find(scene.compositing_node_group.nodes, "WRINKLE_SWITCH")
    wrinkles.inputs[0].default_value = "B" if job["classic"] else "A"
    render = scene.render
    render.resolution_x, render.resolution_y = job["size"]
    render.resolution_percentage = 100
    render.image_settings.file_format = "TARGA_RAW"
    render.image_settings.color_mode = "RGBA"
    render.use_file_extension = False
    render.filepath = job["to"]
    bpy.ops.render.render(write_still=True)
    for picture in [node.image for node in map(lambda name: find(material.node_tree.nodes, name), NODES.values()) if node]:
        if picture:
            bpy.data.images.remove(picture)


if __name__ == "__main__":
    with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as f:
        jobs = json.load(f)
    for each in jobs:
        draw(each)
