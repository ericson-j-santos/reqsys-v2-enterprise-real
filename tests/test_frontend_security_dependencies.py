import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
LOCK = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))


class TestFrontendSecurityDependencies(unittest.TestCase):
    def test_direct_vite_floor_is_patched(self) -> None:
        self.assertEqual(PACKAGE["dependencies"]["vite"], "^8.4.4")
        self.assertEqual(LOCK["packages"][""]["dependencies"]["vite"], "^8.4.4")

    def test_vite_and_follow_redirects_are_patched(self) -> None:
        packages = LOCK["packages"]
        self.assertEqual(packages["node_modules/vite"]["version"], "8.4.4")
        self.assertEqual(
            packages["node_modules/vite"]["integrity"],
            "sha512-UTXAyqEBRcwJNo562rfFirbxBDHRJg7RbYGBdSDsBp+UyZQqc3aOX39Mi0ga4gPT8T0/9w8lMTaDC/RTaJO+RQ==",
        )
        self.assertEqual(packages["node_modules/follow-redirects"]["version"], "1.16.2")
        self.assertEqual(
            packages["node_modules/follow-redirects"]["integrity"],
            "sha512-/kVP2U8z596Ia0gwFrwyIeo74ta5aVmSeU1FfAUMAmcEP5EP7zydmag3SLiN64NaRKef3lxsq7i/g7ltJQDGow==",
        )

    def test_vite_patch_dependency_chain_is_coherent(self) -> None:
        packages = LOCK["packages"]
        vite = packages["node_modules/vite"]
        self.assertEqual(vite["dependencies"]["rolldown"], "~1.5.0")
        self.assertEqual(vite["dependencies"]["postcss"], "^8.5.35")
        rolldown = packages["node_modules/rolldown"]
        self.assertEqual(rolldown["version"], "1.5.1")
        self.assertEqual(rolldown["dependencies"]["@oxc-project/types"], "=0.163.0")
        self.assertEqual(packages["node_modules/@oxc-project/types"]["version"], "0.163.0")
        self.assertEqual(rolldown["dependencies"]["@rolldown/pluginutils"], "^1.0.0")
        self.assertEqual(packages["node_modules/@rolldown/pluginutils"]["version"], "1.0.1")

    def test_all_rolldown_native_bindings_follow_1_5_1(self) -> None:
        packages = LOCK["packages"]
        bindings = {
            path: data
            for path, data in packages.items()
            if path.startswith("node_modules/@rolldown/binding-")
        }
        self.assertEqual(len(bindings), 16)
        self.assertTrue(all(data["version"] == "1.5.1" for data in bindings.values()))
        expected = set(packages["node_modules/rolldown"]["optionalDependencies"])
        actual = {path.removeprefix("node_modules/") for path in bindings}
        self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
