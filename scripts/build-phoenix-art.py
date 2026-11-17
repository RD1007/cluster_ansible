#!/usr/bin/env python3
"""Prepare clipped, recolorable layers from the licensed Craftsmanspace original."""
from copy import deepcopy
from pathlib import Path
import hashlib
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'roles/nuc_monitoring/files/phoenix-art'
SVG = 'http://www.w3.org/2000/svg'
# Visible-ink crop measured in the browser, excluding the source sheet margins.
CROP = (2651.5, 2392.502434274586, 17908, 18777.99415774099)
ET.register_namespace('', SVG)
source = ET.parse(DEST / 'original.svg').getroot()
# The downloaded drawing sheet has a filled design on the left and an outline
# on the right. Its pale paths are the cut-outs of the filled design.
cutouts = [e for e in source if e.tag == f'{{{SVG}}}path' and '#fffbd6' in e.get('style', '')]
assert len(cutouts) == 20
# Coordinates follow existing wing feathers, measured on a 1000px sheet preview.
regions = {
    'cxl05-gpu0': [(84,320),(94,279),(162,185),(183,191),(155,235),(118,290)],
    'cxl05-gpu1': [(85,337),(114,310),(182,198),(205,205),(178,253),(139,308)],
    'cxl05-gpu2': [(106,342),(140,315),(203,214),(221,229),(195,277),(162,317)],
    'cxl05-gpu3': [(132,348),(165,317),(219,237),(241,257),(211,305),(178,330)],
    'cxl07-gpu0': [(424,72),(445,76),(447,229),(456,324),(437,321),(421,274)],
    'cxl07-gpu1': [(405,86),(424,77),(423,254),(439,317),(420,325),(399,277)],
    'cxl07-gpu2': [(385,100),(405,89),(401,260),(420,323),(399,318),(378,270)],
    'cxl07-gpu3': [(361,114),(385,101),(380,254),(400,316),(378,310),(353,245)],
}

def layer(name, polygon=None):
    root = ET.Element(f'{{{SVG}}}svg', {'viewBox':' '.join(str(v) for v in CROP),
        'width':'500', 'height':str(500 * CROP[3] / CROP[2]), 'fill-rule':'evenodd'})
    ET.SubElement(root, f'{{{SVG}}}title').text = f'Craftsmanspace Phoenix bird pattern — {name}'
    defs = ET.SubElement(root, f'{{{SVG}}}defs')
    maskid = f'phoenix-{name}-art'
    mask = ET.SubElement(defs, f'{{{SVG}}}mask', {'id':maskid, 'maskUnits':'userSpaceOnUse',
        'x':'2300','y':'2300','width':'18500','height':'19000', 'style':'mask-type:luminance'})
    ET.SubElement(mask, f'{{{SVG}}}rect', {'x':'2300','y':'2300','width':'18500','height':'19000','fill':'white'})
    for original in cutouts:
        e = deepcopy(original)
        e.attrib.pop('id', None)
        e.set('style', 'fill:black;stroke:black;stroke-width:7.61999989')
        mask.append(e)
    group = ET.SubElement(root, f'{{{SVG}}}g', {'mask':f'url(#{maskid})'})
    if polygon:
        clipid = f'phoenix-{name}-clip'
        clip = ET.SubElement(defs, f'{{{SVG}}}clipPath', {'id':clipid,'clipPathUnits':'userSpaceOnUse'})
        ET.SubElement(clip, f'{{{SVG}}}polygon', {'points':' '.join(f'{x*45.5:g},{y*45.5:g}' for x,y in polygon)})
        group.set('clip-path',f'url(#{clipid})')
    ET.SubElement(group, f'{{{SVG}}}rect', {'x':'2300','y':'2300','width':'18500','height':'19000'})
    ET.ElementTree(root).write(DEST / (name + '.svg'), encoding='unicode', xml_declaration=True)

layer('body')
for name, polygon in regions.items():
    layer(name, polygon)
print('Prepared original-art layers; source SHA256:',hashlib.sha256((DEST/'original.svg').read_bytes()).hexdigest())

# The interlocking GT is kept in its original colors and shape; only blank
# outer viewport space is removed to match the phoenix's visible height.
gt_original = DEST / 'georgia-tech-original.svg'
if gt_original.exists():
    gt = ET.parse(gt_original).getroot()
    gt.set('viewBox', '1 0.9999217142857143 248.25 155.737807')
    gt.set('width', '248.25')
    gt.set('height', '155.737807')
    ET.ElementTree(gt).write(DEST / 'georgia-tech.svg', encoding='unicode', xml_declaration=True)
