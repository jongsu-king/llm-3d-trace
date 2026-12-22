"""Build the .blend test files. Run inside Blender:

    blender -b --factory-startup --python make_fixtures_blender.py -- OUT_DIR

Five files, each isolating one kind of trace:
  scripted_scene.blend   a scene built the way an LLM-written bpy script builds one
  hand_like.blend        negative control: dragged transforms, edited meshes, laid-out nodes
  mcp_env.blend          add-on scene properties, an MCP-fetched asset stamp, a stored key
  generated_like.blend   one dense triangle mesh with a fragmented UV atlas and a square texture
  script_key.blend       a stored script with made-up credentials in its first lines and past the cut

hand_like is still made by code (there is no other way to make a fixture), so
it only shows that the rules stay quiet on values a person would leave behind.
"""
import math
import os
import random
import sys

import bmesh
import bpy

OUT = sys.argv[sys.argv.index("--") + 1]
os.makedirs(OUT, exist_ok=True)

SCRIPT = '''import bpy
import math

# Clear existing objects
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()

def create_material(name, color):
    """Create a simple principled material."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf.inputs["Base Color"].default_value = color
    mat.node_tree.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat

def add_part(name, kind, location, scale, mat):
    """Add one primitive and name it."""
    if kind == "cube":
        bpy.ops.mesh.primitive_cube_add(location=location)
    elif kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(location=location)
    else:
        bpy.ops.mesh.primitive_cylinder_add(location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    obj.data.materials.append(mat)
    return obj

# Create materials
body_mat = create_material("Robot_Body_Mat", (0.2, 0.4, 0.8, 1.0))
eye_mat = create_material("Robot_Eye_Mat", (1.0, 0.9, 0.1, 1.0))

# Create the body
add_part("Robot_Body", "cube", (0, 0, 1.5), (0.8, 0.5, 1.0), body_mat)
# Add the head
add_part("Robot_Head", "sphere", (0, 0, 3.0), (0.6, 0.6, 0.6), body_mat)
# Add the eyes
add_part("Robot_Eye_L", "sphere", (-0.25, -0.5, 3.1), (0.1, 0.1, 0.1), eye_mat)
add_part("Robot_Eye_R", "sphere", (0.25, -0.5, 3.1), (0.1, 0.1, 0.1), eye_mat)
# Add the legs
for i in range(4):
    x = -0.6 + i * 0.4
    add_part(f"Robot_Leg_{i}", "cylinder", (x, 0, 0.25), (0.15, 0.15, 0.25), body_mat)
# Position the antenna
antenna = add_part("Robot_Antenna", "cylinder", (0, 0, 3.8), (0.03, 0.03, 0.3), eye_mat)
antenna.rotation_euler = (0, math.radians(15), 0)

print("Robot created successfully!")
'''


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=False)


def save(name):
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, name), compress=True)


# 1 ---------------------------------------------------------------------
reset()
exec(SCRIPT, {"bpy": bpy, "math": math, "__name__": "fixture"})
platform = bpy.data.meshes.new("Platform_Mesh")
platform.from_pydata([(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0), (-1.5, -1.5, 0.25), (1.5, -1.5, 0.25),
                      (1.5, 1.5, 0.25), (-1.5, 1.5, 0.25), (0, 0, 0.5)],
                     [], [(0, 1, 2, 3), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 8), (5, 6, 8), (6, 7, 8), (7, 4, 8)])
platform.update()
bpy.context.collection.objects.link(bpy.data.objects.new("Robot_Platform", platform))
bpy.data.texts.new("build_robot.py").write(SCRIPT)
save("scripted_scene.blend")

# 2 ---------------------------------------------------------------------
reset()
rng = random.Random(7)
for op in ("primitive_cube_add", "primitive_uv_sphere_add", "primitive_cylinder_add", "primitive_cube_add", "primitive_cone_add"):
    getattr(bpy.ops.mesh, op)()
    ob = bpy.context.object
    ob.location = (rng.uniform(-4, 4), rng.uniform(-4, 4), rng.uniform(0, 3))
    ob.rotation_euler = (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-3, 3))
    s = rng.uniform(0.3, 1.7)
    ob.scale = (s, s * rng.uniform(0.8, 1.2), s)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    for v in bm.verts:
        v.co.x += rng.gauss(0, 0.07)
        v.co.y += rng.gauss(0, 0.07)
        v.co.z += rng.gauss(0, 0.07)
    bmesh.ops.subdivide_edges(bm, edges=list(bm.edges)[:5], cuts=1)
    face = bm.faces[:][0]
    bmesh.ops.inset_region(bm, faces=[face], thickness=0.0731)
    bm.to_mesh(ob.data)
    bm.free()
mat = bpy.data.materials.new("Material.001")
mat.use_nodes = True
for node in mat.node_tree.nodes:
    node.location = (rng.uniform(-500, 300), rng.uniform(-200, 400))
for kind in ("ShaderNodeTexNoise", "ShaderNodeValToRGB", "ShaderNodeBump"):
    node = mat.node_tree.nodes.new(kind)
    node.location = (rng.uniform(-900, -100), rng.uniform(-300, 500))
bpy.data.objects["Cube"].data.materials.append(mat)
save("hand_like.blend")

# 3 ---------------------------------------------------------------------
reset()
bpy.types.Scene.blendermcp_port = bpy.props.IntProperty(default=9876)
bpy.types.Scene.blendermcp_server_running = bpy.props.BoolProperty(default=False)
bpy.types.Scene.blendermcp_use_hyper3d = bpy.props.BoolProperty(default=False)
bpy.types.Scene.blendermcp_hyper3d_api_key = bpy.props.StringProperty(default="")
scene = bpy.context.scene
scene.blendermcp_server_running = True
scene.blendermcp_use_hyper3d = True
scene.blendermcp_hyper3d_api_key = "FIXTURE-NOT-A-REAL-KEY"
bpy.ops.mesh.primitive_plane_add(size=4)
rock = bpy.context.object
rock.name = "rock_moss_set_01"
for block in (rock, rock.data):
    block["polyhaven_id"] = "rock_moss_set_01"
    block["polyhaven_url"] = "https://polyhaven.com/a/rock_moss_set_01"
    block["polyhaven_licence"] = "CC0"
save("mcp_env.blend")
for name in ("blendermcp_port", "blendermcp_server_running", "blendermcp_use_hyper3d", "blendermcp_hyper3d_api_key"):
    delattr(bpy.types.Scene, name)

# 4 ---------------------------------------------------------------------
reset()
for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob)
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=5, radius=1.0)
ob = bpy.context.object
ob.name = "model"
ob.data.name = "model"
bm = bmesh.new()
bm.from_mesh(ob.data)
rng = random.Random(3)
for v in bm.verts:
    v.co *= 1.0 + 0.18 * math.sin(3.1 * v.co.x + 1.3) * math.cos(2.7 * v.co.y) + rng.gauss(0, 0.004)
uv = bm.loops.layers.uv.verify()
for i, face in enumerate(bm.faces):  # every triangle its own chart, like an automatic atlas
    u0, v0 = (i % 128) / 128.0, (i // 128) / 128.0
    for loop, (du, dv) in zip(face.loops, ((0.0, 0.0), (0.006, 0.0), (0.0, 0.006))):
        loop[uv].uv = (u0 + du, v0 + dv)
bm.to_mesh(ob.data)
bm.free()
img = bpy.data.images.new("texture_diffuse", 1024, 1024)
img.pack()
mat = bpy.data.materials.new("Material_0")
mat.use_nodes = True
tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
tex.image = img
tex.location = (-520, 180)
bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
ob.data.materials.append(mat)
ob.location = (0.0, 0.0, 0.8713)
save("generated_like.blend")

# 5 ---------------------------------------------------------------------
reset()
FAKE = "FAKE0" + "Abc123xyz" * 4  # same recipe as test_detect.FAKE
bpy.ops.mesh.primitive_cube_add(location=(1, 2, 3))
bpy.context.object.name = "Statue_Base"
bpy.context.object["note"] = "ts" + "k_" + FAKE
bpy.data.texts.new("generate.py").write(
    'import bpy\nAPI_KEY = "%s"\nHEADERS = {"Authorization": "Bearer %s"}\nbpy.ops.mesh.primitive_cube_add()\n'
    'bpy.context.object.name = "Statue_Base"\n' % (FAKE, FAKE)
    + "# filler\n" * 22300 + 'LATE_TOKEN = "%s"\n' % FAKE)
save("script_key.blend")
print("FIXTURES_DONE", sorted(os.listdir(OUT)))
