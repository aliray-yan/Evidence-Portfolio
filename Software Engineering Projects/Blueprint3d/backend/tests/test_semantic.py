import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
import cv2
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('semantic_worker',ROOT/'backend/src/services/blueprint-processing/worker/semantic_plan.py')
worker=importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
sys.path.insert(0,str(ROOT/'evaluation'))
import blueprints
import grade

DRAWN={d['id']:d for d in blueprints.designed()}

def draw(test,name):
    directory=tempfile.TemporaryDirectory();test.addCleanup(directory.cleanup)
    path=blueprints.write(DRAWN[name],directory.name)
    truth=grade.json.loads((path.parent/(path.stem+'.truth.json')).read_text(encoding='utf-8'))
    return path,truth

class DimensionAwareTests(unittest.TestCase):
    def test_imperial_and_shared_metric_units(self):
        self.assertAlmostEqual(worker.parse_length('40′-1½″'),12.2301)
        self.assertAlmostEqual(worker.parse_length("14'-9\""),4.4958)
        self.assertIsNone(worker.parse_length("8'-104\""))
        self.assertIsNone(worker.parse_length('13'))
        metric=worker.parse_room_dimensions('3.5 × 4.2 m')
        self.assertEqual((metric['width'],metric['length']),(3.5,4.2))

    def test_blank_drawing_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            image=Path(directory)/'plan.png'
            cv2.imwrite(str(image),np.full((300,300),255,dtype=np.uint8))
            with self.assertRaisesRegex(ValueError,'No clear walls'):
                worker.analyze(str(image),10,10)

    def test_misread_and_mixed_sizes(self):
        self.assertEqual(worker.parse_pair('4775 x 3775')[:2],(4.775,3.775))
        width,length,_=worker.parse_pair("11'-4½\" x 9'-6\"")
        self.assertAlmostEqual(width,(11+4.5/12)*.3048)
        self.assertAlmostEqual(length,9.5*.3048)
        self.assertIsNone(worker.parse_pair('BEDROOM'))
        self.assertEqual(worker.room_name('MASTERBEDROOM'),'Master Bedroom')
        self.assertFalse(worker.looks_like_room('OPEN TO SKY'))

    def grade_at_least(self,name,marks):
        path,truth=draw(self,name)
        plan=worker.analyze(str(path))
        self.assertGreaterEqual(sum(grade.score(plan,truth).values()),marks)
        return path,truth,plan

    def test_filled_walls_with_crowded_doors(self):
        # Door leaves drawn side by side once read as extra hall walls.
        _,truth,plan=self.grade_at_least('01-solid-metric',94)
        self.assertEqual(len(plan['rooms']),len(truth['rooms']))

    def test_diagonal_wall(self):
        self.grade_at_least('09-diagonal-wall',94)

    def test_photo_is_straightened(self):
        _,_,plan=self.grade_at_least('04-phone-photo',92)
        self.assertNotEqual(plan['metadata']['imageRegistration']['rotation'],0)

    def test_phone_photo_orientation_is_applied(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            image=Image.new('RGB',(120,80),'white');exif=image.getexif();exif[274]=6
            image.save(Path(directory)/'turned.jpg',exif=exif)
            self.assertEqual(worker.load_gray(str(Path(directory)/'turned.jpg')).shape,(120,80))

    def test_pdf_is_read_without_other_programs(self):
        from PIL import Image
        path,truth=draw(self,'03-blueprint-blue')
        document=path.with_suffix('.pdf')
        Image.open(path).convert('RGB').save(document,resolution=150)
        self.assertGreaterEqual(sum(grade.score(worker.analyze(str(document)),truth).values()),92)

    def test_architectural_fixture_preserves_readable_measurements(self):
        # A cluttered 585-pixel scan: labels must be read, and geometry is a draft.
        plan=worker.analyze(str(ROOT/'frontend/public/reference/map1.png'),12.2301,21.336)
        rooms={room['name']:room for room in plan['rooms']}
        for name,(width,length) in {'Master Bedroom':(21,15),'Kitchen':(13,14.75),'Drawing':(13,19),'Car Porch':(18.5,18.25)}.items():
            self.assertAlmostEqual(rooms[name]['declaredSize']['width'],width*.3048)
            self.assertAlmostEqual(rooms[name]['declaredSize']['length'],length*.3048)
        for name,size in {'Kitchen':(13,14.75),'Master Bath':(13,9)}.items():
            self.assertEqual(rooms[name]['dimensionStatus'],'matched')
            xs=[p['x'] for p in rooms[name]['boundary']];ys=[p['y'] for p in rooms[name]['boundary']]
            self.assertAlmostEqual(max(xs)-min(xs),size[0]*.3048,delta=.15)
            self.assertAlmostEqual(max(ys)-min(ys),size[1]*.3048,delta=.15)
        self.assertEqual(plan['metadata']['accuracyStatus'],'draft')
        self.assertGreater(plan['metadata']['imageRegistration']['left'],20)
        self.assertTrue(any(room['dimensionStatus']=='review' for room in plan['rooms']))
        for wall in plan['walls']:
            for p in (wall['start'],wall['end']):
                self.assertTrue(-.01<=p['x']<=12.24)
                self.assertTrue(-.01<=p['y']<=21.35)

if __name__=='__main__':unittest.main()
