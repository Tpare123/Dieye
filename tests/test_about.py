import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from about import HOME, inspect_release, delay, VERSION


def example(tag):
    name = f"Dieye-{tag}-Windows-x64.zip"
    return dict(tag_name=tag, draft=False, prerelease=False,
                html_url=HOME+"/releases/tag/"+tag,
                assets=[dict(name=name, size=1234, state="uploaded", digest="sha256:"+"a"*64,
                             browser_download_url=HOME+"/releases/download/"+tag+"/"+name)])


class ReleaseChecks(unittest.TestCase):
    def test_versions(self):
        self.assertFalse(inspect_release(example("v"+VERSION))[0])
        self.assertTrue(inspect_release(example("v999.0.0"))[0])
        self.assertFalse(inspect_release(example("v0.9.9"))[0])

    def test_untrusted(self):
        sample=example("v2.0.0")
        for field,value in [("prerelease",True),("draft",True),("html_url","https://example.org"),
                            ("tag_name","v2.0.0-beta"),("assets",[])]:
            with self.assertRaises(ValueError):
                inspect_release(dict(sample,**{field:value}))
        for field,value in [("browser_download_url","https://example.org"),("digest","sha256:bad"),
                            ("size",0),("name","Dieye-v2.0.0-ARM.zip")]:
            data=copy.deepcopy(sample)
            data["assets"][0][field]=value
            with self.assertRaises(ValueError):
                inspect_release(data)

    def test_backoff(self):
        self.assertEqual(delay({"retry-after":"45"}),45)
        self.assertEqual(delay({}),60)
