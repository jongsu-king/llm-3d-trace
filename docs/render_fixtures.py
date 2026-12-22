"""Render one test file for the README. Run inside Blender; nothing is saved to the .blend.

    blender -b --factory-startup --disable-autoexec FILE.blend --python docs/render_fixtures.py -- OUT.png
"""
import json
import sys

import bpy
from mathutils import Vector

out = sys.argv[sys.argv.index("--") + 1]
scene = bpy.context.scene

corners = [o.matrix_world @ Vector(c) for o in scene.objects if o.type == "MESH" for c in o.bound_box]
low = Vector([min(p[i] for p in corners) for i in range(3)])
high = Vector([max(p[i] for p in corners) for i in range(3)])
direction = Vector((0.62, -1.0, 0.45)).normalized()

camera = bpy.data.objects.new("README camera", bpy.data.cameras.new("README camera"))
scene.collection.objects.link(camera)
camera.location = (low + high) / 2 + direction * (high - low).length * 1.75
camera.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
scene.camera = camera

# Where the nodes of each material sit, for the second panel of the figure.
layout = {}
for mat in bpy.data.materials:
    if mat.node_tree:
        layout[mat.name] = [[n.name, n.location.x, n.location.y] for n in mat.node_tree.nodes]
        for node in mat.node_tree.nodes:  # Workbench shows the viewport color, so copy the shader's
            if node.type == "BSDF_PRINCIPLED" and not node.inputs["Base Color"].is_linked:
                mat.diffuse_color = node.inputs["Base Color"].default_value
with open(out + ".nodes.json", "w", encoding="utf-8") as handle:
    json.dump(layout, handle)

scene.render.engine = "BLENDER_WORKBENCH"
shading = scene.display.shading
shading.light, shading.color_type = "STUDIO", "MATERIAL"
shading.show_shadows = shading.show_cavity = shading.show_object_outline = True
scene.display.render_aa = "16"
scene.render.film_transparent = True
scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 900, 800, 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = out
bpy.ops.render.render(write_still=True)
