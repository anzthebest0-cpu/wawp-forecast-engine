"""The publication inventory cap must be enforced before release upload."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from titan_image_release import inventory_size,preflight,MAX_INVENTORY_BYTES

class InventoryTests(unittest.TestCase):
    def test_limit(self):
        self.assertEqual(inventory_size([("catalog.json",1),("panels/x.webp",MAX_INVENTORY_BYTES-2)]),MAX_INVENTORY_BYTES-1)
        with self.assertRaisesRegex(ValueError,"Unsafe image ZIP inventory"):
            inventory_size([("catalog.json",1),("panels/x.webp",MAX_INVENTORY_BYTES-1)])
        with self.assertRaises(ValueError):inventory_size([("x",1),("x",2)])
        with self.assertRaises(ValueError):inventory_size([])

    def test_preflight_counts_catalogue(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);a=root/"catalog.json";b=root/"image.webp"
            a.write_bytes(b"catalog");b.write_bytes(b"image")
            self.assertEqual(preflight({"catalog.json":a,"panels/x.webp":b}),12)

if __name__=="__main__":unittest.main()
