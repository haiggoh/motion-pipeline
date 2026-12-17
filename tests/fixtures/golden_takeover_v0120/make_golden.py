"""Build the 0.12 takeover fixture project and dump its scene pages. argv: <tree> <project dir> <out dir>"""
import glob, json, os, shutil, sys
tree, pdir, out = sys.argv[1:4]
sys.path[:0] = [tree, os.path.join(tree, 'tests')]
import motion_pipeline
assert motion_pipeline.__file__.startswith(tree), motion_pipeline.__file__
from projfix import make_project
from motion_pipeline import generate, project
d = make_project(pdir)
p = project.load(d)
p['decisions'] = {'text_mode': 'takeover', 'density': 'key-moments'}
project.save(d, p)
os.makedirs(os.path.join(d, 'ai_graphics'), exist_ok=True)
json.dump({'graphics': [], 'text': {'takeover': [{'from': 'w5', 'to': 'w7'}]}},
          open(os.path.join(d, 'ai_graphics', 'manifest.json'), 'w'))
generate.generate(d)
os.makedirs(out, exist_ok=True)
for f in sorted(glob.glob(os.path.join(d, 'src', 'scene_*.html'))):
    shutil.copy(f, out)
print(motion_pipeline.__file__, len(os.listdir(out)))
