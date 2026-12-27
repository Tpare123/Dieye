import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import print_spool as s

class PrintTests(unittest.TestCase):
    def test_ranges(self):
        self.assertEqual(s.pages('2，4-5',5),[1,3,4])
        for v in ['0','2-1','1-6','1,1','2,1-3','','4,','x']:
            with self.assertRaises(ValueError):s.pages(v,5)
    def test_copies(self):
        self.assertEqual(list(s.sequence([0,1,2],2,True,True)),[0,1,2,None,0,1,2])
        self.assertEqual(list(s.sequence([0,1],2,False,False)),[0,0,1,1])
        self.assertEqual(list(s.sequence([2,0],2,True,False)),[2,0,2,0])
    def test_fit(self):
        for w,h in [(500,780),(840,595)]:
            x,y,a,b,ang=s.placement(s.fitz.Rect(0,0,w,h),(2100,2970,300,300),False)
            self.assertGreaterEqual(min(x,y),0)
            self.assertLessEqual(x+a,2100);self.assertLessEqual(y+b,2970)
            self.assertEqual(ang,90 if w>h else 0)
