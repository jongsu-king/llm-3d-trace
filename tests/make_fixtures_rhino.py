"""Build the .3dm test files with rhino3dm (no Rhino needed):

    python make_fixtures_rhino.py OUT_DIR

  scripted.3dm   named, numbered boxes on a named layer with generation-style user text
  plain.3dm      unnamed geometry at untidy coordinates on a default layer

Both are written by openNURBS, so both show "written by a library"; the
Rhino-saved case is covered with hand-built facts in test_rules.py.
"""
import os
import random
import sys

import rhino3dm as r

OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)

model = r.File3dm()
model.Settings.ModelUnitSystem = r.UnitSystem.Millimeters
layer = r.Layer()
layer.Name = "Pavilion_Columns"
model.Layers.Add(layer)
for i in range(8):
    attrs = r.ObjectAttributes()
    attrs.Name = "Column_%d" % i
    attrs.LayerIndex = 0
    attrs.SetUserString("prompt", "a pavilion with eight columns")
    attrs.SetUserString("api_key", "FIXTURE-NOT-A-REAL-KEY")
    box = r.BoundingBox(r.Point3d(i * 1500.0, 0.0, 0.0), r.Point3d(i * 1500.0 + 300.0, 300.0, 3200.0))
    model.Objects.AddBrep(r.Brep.CreateFromBox(box), attrs)
attrs = r.ObjectAttributes()
attrs.Name = "Roof_Slab"
attrs.LayerIndex = 0
model.Objects.AddBrep(r.Brep.CreateFromBox(r.BoundingBox(r.Point3d(-500.0, -500.0, 3200.0), r.Point3d(11300.0, 800.0, 3450.0))), attrs)
model.Write(os.path.join(OUT, "scripted.3dm"), 8)

rng = random.Random(11)
model = r.File3dm()
layer = r.Layer()
layer.Name = "Default"
model.Layers.Add(layer)
for _ in range(9):
    x, y, z = rng.uniform(-80, 80), rng.uniform(-80, 80), rng.uniform(0, 30)
    box = r.BoundingBox(r.Point3d(x, y, z), r.Point3d(x + rng.uniform(3, 40), y + rng.uniform(3, 40), z + rng.uniform(3, 40)))
    model.Objects.AddBrep(r.Brep.CreateFromBox(box), None)
model.Objects.AddSphere(r.Sphere(r.Point3d(rng.uniform(-9, 9), rng.uniform(-9, 9), 4.4172), 7.3391), None)
model.Write(os.path.join(OUT, "plain.3dm"), 8)
print("FIXTURES_DONE", sorted(os.listdir(OUT)))
