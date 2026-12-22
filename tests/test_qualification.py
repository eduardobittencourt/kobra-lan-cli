"""Offline unit tests for the centralized hardware qualification registry."""
from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import tempfile
import unittest

from kobra_lan import qualification as q
from kobra_lan.config import Config, ProtocolError


class QualificationRegistryTests(unittest.TestCase):
    def test_profile_and_registry_are_immutable(self):
        self.assertEqual(q.KOBRA_X.model_id, 20030)
        self.assertEqual(q.KOBRA_X.model_name, "Anycubic Kobra X")
        self.assertEqual(q.KOBRA_X.short_name, "Kobra X")
        self.assertEqual(q.QUALIFIED_FIRMWARE, "2.0.2.2")
        self.assertEqual(q.KOBRA_X.firmware_versions, frozenset({"2.0.2.2", "2.0.2.8", "2.0.3.0"}))
        self.assertEqual(q.QUALIFICATION_SUMMARY, "Kobra X model 20030 / firmware 2.0.2.2, 2.0.2.8, 2.0.3.0")
        self.assertIs(q.QUALIFIED_PRINTERS[20030], q.KOBRA_X)

        with self.assertRaises(TypeError):
            q.QUALIFIED_PRINTERS[20031] = q.KOBRA_X
        with self.assertRaises(FrozenInstanceError):
            q.KOBRA_X.model_id = 20031
        with self.assertRaises(FrozenInstanceError):
            q.KOBRA_X.onboard_box.slot_count = 8
        with self.assertRaises(FrozenInstanceError):
            q.KOBRA_X.start_evidence[0].slot_maps = frozenset()

    def test_model_id_lookup_and_normalization(self):
        self.assertIs(q.qualification_for_model_id(20030), q.KOBRA_X)
        for bad in (20031, "20030", None, True, False, 20030.0):
            with self.subTest(bad=bad):
                self.assertIsNone(q.qualification_for_model_id(bad))

        for values in ([20030], ["20030"], [20030, "20030"], ("20030", 20030)):
            with self.subTest(values=values):
                self.assertEqual(q.normalize_qualified_model_id(values), 20030)

        for values in (
            [],
            [20031],
            ["20031"],
            ["020030"],
            [" 20030 "],
            [20030, 20031],
            [20030, "20031"],
            [True],
            [20030.0],
            [None],
        ):
            with self.subTest(values=values):
                self.assertIsNone(q.normalize_qualified_model_id(values))

    def test_profile_firmware_validation(self):
        self.assertTrue(q.is_qualified_profile_firmware(None))
        self.assertTrue(q.is_qualified_profile_firmware("2.0.2.2"))
        self.assertTrue(q.is_qualified_profile_firmware("2.0.2.8"))
        self.assertTrue(q.is_qualified_profile_firmware("2.0.3.0"))
        for bad in ("2.0.2.3", "", " 2.0.2.2", 2022, True):
            with self.subTest(bad=bad):
                self.assertFalse(q.is_qualified_profile_firmware(bad))

    def test_info_compatibility_issue_and_precedence(self):
        base = {
            "model": "Anycubic Kobra X",
            "version": "2.0.2.2",
            "state": "free",
            "deviceId": "Synthetic01",
            "modelId": 20030,
            "modeId": "20030",
        }
        self.assertIsNone(q.info_compatibility_issue(20030, "Synthetic01", base))
        self.assertIsNone(q.info_compatibility_issue(20030, "Synthetic01", {**base, "version": "2.0.2.8"}))
        self.assertIsNone(q.info_compatibility_issue(20030, "Synthetic01", {**base, "version": "2.0.3.0"}))
        # Optional IDs may be omitted cleanly.
        self.assertIsNone(
            q.info_compatibility_issue(
                20030,
                "Synthetic01",
                {"model": "Anycubic Kobra X", "version": "2.0.2.2", "state": "printing"},
            )
        )

        # Missing required fields without conflict -> qualification_incomplete.
        for missing in ("model", "version", "state"):
            with self.subTest(missing=missing):
                partial = {k: v for k, v in base.items() if k != missing}
                self.assertEqual(
                    q.info_compatibility_issue(20030, "Synthetic01", partial),
                    "qualification_incomplete",
                )
                partial_none = {**base, missing: None}
                self.assertEqual(
                    q.info_compatibility_issue(20030, "Synthetic01", partial_none),
                    "qualification_incomplete",
                )

        # Conflicts always take precedence over missing required fields.
        conflicts = (
            {**base, "model": "Other Printer", "version": None},
            {**base, "version": "2.0.2.3", "state": None},
            {**base, "version": 2022},
            {**base, "deviceId": "Other01", "state": None},
            {**base, "deviceId": None},
            {**base, "modelId": 20031, "version": None},
            {**base, "modelId": None},
            {**base, "modelId": True},
            {**base, "modeId": "20031", "model": None},
            {**base, "state": ""},
            {**base, "state": "\x1b[31m"},
            {**base, "state": "x" * 81},
            {**base, "state": 123},
        )
        for info in conflicts:
            with self.subTest(info=info):
                self.assertEqual(
                    q.info_compatibility_issue(20030, "Synthetic01", info),
                    "outside_qualification",
                )

        # Unqualified model_id or non-mapping info -> outside_qualification.
        self.assertEqual(q.info_compatibility_issue(20031, "Synthetic01", base), "outside_qualification")
        self.assertEqual(q.info_compatibility_issue(20030, "Synthetic01", None), "outside_qualification")

    def test_remote_model_and_slicer_marker_checks(self):
        self.assertTrue(q.is_qualified_remote_model(20030, "Anycubic Kobra X"))
        self.assertFalse(q.is_qualified_remote_model(20030, "Other"))
        self.assertFalse(q.is_qualified_remote_model(20030, None))
        self.assertFalse(q.is_qualified_remote_model(20031, "Anycubic Kobra X"))

        valid = b"; header\n; printer_model = Anycubic Kobra X\nG1 X0\n"
        self.assertTrue(q.matches_slicer_model_marker(valid))
        self.assertTrue(q.matches_slicer_model_marker(valid, 20030))
        self.assertFalse(q.matches_slicer_model_marker(valid, 20031))
        self.assertFalse(q.matches_slicer_model_marker(b"; printer_model = Other\n"))
        self.assertFalse(q.matches_slicer_model_marker("; printer_model = Anycubic Kobra X"))

    def test_onboard_topology_and_slot_bounds(self):
        topo = q.onboard_topology(20030)
        self.assertEqual(topo, q.OnboardBoxTopology(box_id=-1, box_kind="onboard", slot_count=4))
        self.assertEqual(q.onboard_topology(), topo)
        self.assertIsNone(q.onboard_topology(20031))
        self.assertIsNone(q.onboard_topology(None))

        for slot in (1, 2, 3, 4):
            self.assertTrue(q.is_valid_onboard_slot(20030, slot))
        for bad_slot in (0, 5, -1, "1", True, False, None, 1.0):
            with self.subTest(bad_slot=bad_slot):
                self.assertFalse(q.is_valid_onboard_slot(20030, bad_slot))
        self.assertFalse(q.is_valid_onboard_slot(20031, 1))

    def test_start_control_and_delete_hardware_validation_predicates(self):
        # Observed baseline-prep (auto=on, vib=off, flow=off) PLA High Speed across all onboard mapping classes.
        observed_baseline_pla_maps = (
            ("slot 1 single", {0: 1}),
            ("slot 2 single", {0: 2}),
            ("slot 3 single", {0: 3}),
            ("slot 4 single", {0: 4}),
            ("non-zero single paint_index", {2: 3}),
            ("4-color contiguous 1:1", {0: 1, 1: 2, 2: 3, 3: 4}),
            ("4-color reordered dict", {3: 4, 0: 1, 2: 3, 1: 2}),
            ("2-color cross-remapped subset", {0: 2, 1: 1}),
            ("2-color sparse indices", {0: 1, 2: 3}),
            ("3-color cross-remapped subset", {0: 4, 1: 2, 2: 1}),
            ("shared physical slot 2-color", {0: 1, 1: 1}),
            ("shared physical slot 4-color", {0: 1, 1: 1, 2: 3, 3: 4}),
        )
        for label, slot_map in observed_baseline_pla_maps:
            materials = {paint_index: "PLA High Speed" for paint_index in slot_map}
            with self.subTest(case=label):
                self.assertTrue(
                    q.is_start_hardware_validated(
                        20030,
                        "2.0.2.2",
                        slot_map=slot_map,
                        materials=materials,
                        auto_leveling=True,
                        vibration_compensation=False,
                        flow_calibration=False,
                    )
                )

        # Observed single-filament slot 1 PLA High Speed across alternative single-flag prep tuples.
        for auto, vib, flow in ((False, False, False), (False, True, False), (False, False, True)):
            with self.subTest(alt_prep=(auto, vib, flow)):
                self.assertTrue(
                    q.is_start_hardware_validated(
                        20030,
                        "2.0.2.2",
                        slot_map={0: 1},
                        materials={0: "PLA High Speed"},
                        auto_leveling=auto,
                        vibration_compensation=vib,
                        flow_calibration=flow,
                    )
                )

        # Observed single-filament PETG on onboard slot 4 with baseline prep flags.
        self.assertTrue(
            q.is_start_hardware_validated(
                20030,
                "2.0.2.2",
                slot_map={0: 4},
                materials={0: "PETG"},
                auto_leveling=True,
                vibration_compensation=False,
                flow_calibration=False,
            )
        )

        four_color_materials = {0: "PLA High Speed", 1: "PLA High Speed", 2: "PLA High Speed", 3: "PLA High Speed"}
        # Unobserved combinations must remain False.
        negative_cases = (
            ("alt prep unobserved slot 3 off/off/off", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 3}, materials={0: "PLA High Speed"}, auto_leveling=False, vibration_compensation=False, flow_calibration=False)),
            ("alt prep shared slot off/on/off", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1, 1: 1}, materials={0: "PLA High Speed", 1: "PLA High Speed"}, auto_leveling=False, vibration_compensation=True, flow_calibration=False)),
            ("alt prep shared slot off/off/on", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1, 1: 1}, materials={0: "PLA High Speed", 1: "PLA High Speed"}, auto_leveling=False, vibration_compensation=False, flow_calibration=True)),
            ("alt prep multicolor off/off/off", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1, 1: 2, 2: 3, 3: 4}, materials=four_color_materials, auto_leveling=False, vibration_compensation=False, flow_calibration=False)),
            ("alt prep multicolor off/on/off", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1, 1: 2, 2: 3, 3: 4}, materials=four_color_materials, auto_leveling=False, vibration_compensation=True, flow_calibration=False)),
            ("alt prep multicolor off/off/on", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1, 1: 2, 2: 3, 3: 4}, materials=four_color_materials, auto_leveling=False, vibration_compensation=False, flow_calibration=True)),
            ("unobserved prep auto+vib", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1}, materials={0: "PLA High Speed"}, auto_leveling=True, vibration_compensation=True, flow_calibration=False)),
            ("unobserved prep auto+flow", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1}, materials={0: "PLA High Speed"}, auto_leveling=True, vibration_compensation=False, flow_calibration=True)),
            ("unobserved prep vib+flow", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1}, materials={0: "PLA High Speed"}, auto_leveling=False, vibration_compensation=True, flow_calibration=True)),
            ("unobserved prep all on", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1}, materials={0: "PLA High Speed"}, auto_leveling=True, vibration_compensation=True, flow_calibration=True)),
            ("PETG untested slot 1", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1}, materials={0: "PETG"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("PETG untested non-zero index", dict(model_id=20030, firmware="2.0.2.2", slot_map={2: 4}, materials={2: "PETG"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("PETG untested multicolor", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 4, 1: 4}, materials={0: "PETG", 1: "PETG"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("PETG untested prep off/off/off", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 4}, materials={0: "PETG"}, auto_leveling=False, vibration_compensation=False, flow_calibration=False)),
            ("PETG untested prep vib on", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 4}, materials={0: "PETG"}, auto_leveling=False, vibration_compensation=True, flow_calibration=False)),
            ("PETG untested prep flow on", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 4}, materials={0: "PETG"}, auto_leveling=False, vibration_compensation=False, flow_calibration=True)),
            ("mixed PLA High Speed + PETG", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1, 2: 4}, materials={0: "PLA High Speed", 2: "PETG"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("material plain PLA", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1}, materials={0: "PLA"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("material TPU", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1}, materials={0: "TPU"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("multicolor mixed material", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1, 1: 2, 2: 3, 3: 4}, materials={0: "PLA High Speed", 1: "PLA High Speed", 2: "PLA High Speed", 3: "PLA"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("multicolor unobserved prep auto+vib", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1, 1: 2, 2: 3, 3: 4}, materials=four_color_materials, auto_leveling=True, vibration_compensation=True, flow_calibration=False)),
            ("multicolor unobserved prep auto+flow", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1, 1: 2, 2: 3, 3: 4}, materials=four_color_materials, auto_leveling=True, vibration_compensation=False, flow_calibration=True)),
            ("multicolor unqualified firmware", dict(model_id=20030, firmware="2.0.2.3", slot_map={0: 1, 1: 2, 2: 3, 3: 4}, materials=four_color_materials, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("negative paint_index", dict(model_id=20030, firmware="2.0.2.2", slot_map={-1: 1}, materials={-1: "PLA High Speed"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("bool paint_index", dict(model_id=20030, firmware="2.0.2.2", slot_map={True: 1}, materials={True: "PLA High Speed"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("empty mapping", dict(model_id=20030, firmware="2.0.2.2", slot_map={}, materials={}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("mismatched keys", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1}, materials={1: "PLA High Speed"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("unqualified firmware", dict(model_id=20030, firmware="2.0.2.3", slot_map={0: 1}, materials={0: "PLA High Speed"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("unvalidated start on 2.0.2.8", dict(model_id=20030, firmware="2.0.2.8", slot_map={0: 1}, materials={0: "PLA High Speed"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("unvalidated start on 2.0.3.0", dict(model_id=20030, firmware="2.0.3.0", slot_map={0: 1}, materials={0: "PLA High Speed"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("unqualified model", dict(model_id=20031, firmware="2.0.2.2", slot_map={0: 1}, materials={0: "PLA High Speed"}, auto_leveling=True, vibration_compensation=False, flow_calibration=False)),
            ("non-bool prep flag", dict(model_id=20030, firmware="2.0.2.2", slot_map={0: 1}, materials={0: "PLA High Speed"}, auto_leveling=1, vibration_compensation=False, flow_calibration=False)),
        )
        for label, kwargs in negative_cases:
            with self.subTest(case=label):
                self.assertFalse(q.is_start_hardware_validated(**kwargs))

        # Distinct-only evidence helper refuses shared physical slots unless explicitly allowed.
        distinct_only = q.StartHardwareEvidence(
            slot_maps=frozenset(),
            materials=frozenset({"PLA High Speed"}),
            auto_leveling=True,
            vibration_compensation=False,
            flow_calibration=False,
            allow_any_distinct_onboard_slot_map=True,
            allow_shared_onboard_slots=False,
        )
        self.assertTrue(q._evidence_matches_slot_map(distinct_only, ((0, 2), (1, 1))))
        self.assertFalse(q._evidence_matches_slot_map(distinct_only, ((0, 1), (1, 1))))

        self.assertTrue(q.is_control_hardware_validated(20030, "2.0.2.2"))
        self.assertFalse(q.is_control_hardware_validated(20030, "2.0.2.8"))
        self.assertFalse(q.is_control_hardware_validated(20030, "2.0.3.0"))
        self.assertFalse(q.is_control_hardware_validated(20030, "2.0.2.3"))
        self.assertFalse(q.is_control_hardware_validated(20031, "2.0.2.2"))

        self.assertTrue(q.KOBRA_X.delete_hardware_validated)
        self.assertTrue(q.is_delete_hardware_validated(20030, "2.0.2.2"))
        self.assertFalse(q.is_delete_hardware_validated(20030, "2.0.2.8"))
        self.assertFalse(q.is_delete_hardware_validated(20030, "2.0.3.0"))
        self.assertFalse(q.is_delete_hardware_validated(20030, "2.0.2.3"))
        self.assertFalse(q.is_delete_hardware_validated(20031, "2.0.2.2"))
        self.assertFalse(q.is_delete_hardware_validated(20030, None))
        self.assertFalse(q.is_delete_hardware_validated(True, "2.0.2.2"))

        self.assertTrue(q.KOBRA_X.camera_hardware_validated)
        self.assertTrue(q.is_camera_hardware_validated(20030, "2.0.2.2"))
        self.assertTrue(q.is_camera_hardware_validated(20030, "2.0.2.8"))
        self.assertTrue(q.is_camera_hardware_validated(20030, "2.0.3.0"))
        self.assertFalse(q.is_camera_hardware_validated(20030, "2.0.2.3"))
        self.assertFalse(q.is_camera_hardware_validated(20031, "2.0.2.2"))
        self.assertFalse(q.is_camera_hardware_validated(20030, None))
        self.assertFalse(q.is_camera_hardware_validated(True, "2.0.2.2"))

        self.assertTrue(q.KOBRA_X.discovery_hardware_validated)
        self.assertTrue(q.is_discovery_hardware_validated(20030, "2.0.2.2"))
        self.assertFalse(q.is_discovery_hardware_validated(20030, "2.0.2.8"))
        self.assertFalse(q.is_discovery_hardware_validated(20030, "2.0.3.0"))
        self.assertFalse(q.is_discovery_hardware_validated(20030, "2.0.2.3"))
        self.assertFalse(q.is_discovery_hardware_validated(20031, "2.0.2.2"))
        self.assertFalse(q.is_discovery_hardware_validated(20030, None))
        self.assertFalse(q.is_discovery_hardware_validated(True, "2.0.2.2"))

        self.assertTrue(q.KOBRA_X.light_hardware_validated)
        self.assertFalse(q.is_light_hardware_validated(20030, "2.0.2.2"))
        self.assertTrue(q.is_light_hardware_validated(20030, "2.0.2.8"))
        self.assertFalse(q.is_light_hardware_validated(20030, "2.0.3.0"))
        self.assertFalse(q.is_light_hardware_validated(20030, "2.0.2.3"))
        self.assertFalse(q.is_light_hardware_validated(20031, "2.0.2.2"))
        self.assertFalse(q.is_light_hardware_validated(20030, None))
        self.assertFalse(q.is_light_hardware_validated(True, "2.0.2.8"))

        self.assertTrue(q.KOBRA_X.preview_hardware_validated)
        self.assertFalse(q.is_preview_hardware_validated(20030, "2.0.2.2"))
        self.assertTrue(q.is_preview_hardware_validated(20030, "2.0.2.8"))
        self.assertTrue(q.is_preview_hardware_validated(20030, "2.0.3.0"))
        self.assertFalse(q.is_preview_hardware_validated(20030, "2.0.2.3"))
        self.assertFalse(q.is_preview_hardware_validated(20031, "2.0.2.8"))
        self.assertFalse(q.is_preview_hardware_validated(20030, None))
        self.assertFalse(q.is_preview_hardware_validated(True, "2.0.2.8"))

        default_profile = q.PrinterQualification(
            model_id=99999,
            model_name="Synthetic",
            short_name="Synthetic",
            firmware_versions=frozenset({"1.0.0"}),
            slicer_name="Slicer",
            gcode_model_marker=b"; printer_model = Synthetic",
            onboard_box=q.KOBRA_X.onboard_box,
            start_evidence=(),
            control_hardware_validated=False,
            delete_hardware_validated=False,
        )
        self.assertFalse(default_profile.camera_hardware_validated)
        self.assertFalse(default_profile.discovery_hardware_validated)
        self.assertFalse(default_profile.light_hardware_validated)
        self.assertFalse(default_profile.preview_hardware_validated)
        self.assertIsNone(default_profile.chamber_light_type)

    def test_experimental_lan_family_registry_and_tier_rules(self):
        self.assertEqual(q.QUALIFICATION_TIER_QUALIFIED, "qualified")
        self.assertEqual(q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY, "experimental_readonly")
        self.assertEqual(q.KOBRA_X.chamber_light_type, 3)

        expected = {
            20024: ("Anycubic Kobra 3", "Kobra 3"),
            20025: ("Anycubic Kobra S1", "Kobra S1"),
            20026: ("Anycubic Kobra 3 Max", "Kobra 3 Max"),
            20027: ("Anycubic Kobra 3 V2", "Kobra 3 V2"),
            20028: ("Anycubic Kobra 4", "Kobra 4"),
            20029: ("Anycubic Kobra S1 Max", "Kobra S1 Max"),
        }
        self.assertEqual(set(q.EXPERIMENTAL_LAN_PRINTERS.keys()), set(expected.keys()))
        self.assertEqual(set(q.ALL_KNOWN_LAN_PRINTERS.keys()), set(expected.keys()) | {20030})
        self.assertEqual(set(q.QUALIFIED_PRINTERS.keys()), {20030})

        with self.assertRaises(TypeError):
            q.EXPERIMENTAL_LAN_PRINTERS[20099] = q.KOBRA_X
        with self.assertRaises(TypeError):
            q.ALL_KNOWN_LAN_PRINTERS[20099] = q.KOBRA_X

        for model_id, (model_name, short_name) in expected.items():
            with self.subTest(model_id=model_id):
                entry = q.EXPERIMENTAL_LAN_PRINTERS[model_id]
                self.assertEqual(entry.model_name, model_name)
                self.assertEqual(entry.short_name, short_name)
                self.assertEqual(
                    entry.gcode_model_marker,
                    f"; printer_model = {model_name}".encode("ascii"),
                )
                self.assertEqual(entry.chamber_light_type, 1)
                self.assertIsNone(entry.onboard_box)
                self.assertEqual(entry.firmware_versions, frozenset())
                self.assertFalse(entry.control_hardware_validated)
                self.assertFalse(entry.delete_hardware_validated)
                self.assertFalse(entry.camera_hardware_validated)
                self.assertFalse(entry.discovery_hardware_validated)
                self.assertFalse(entry.light_hardware_validated)
                self.assertFalse(entry.preview_hardware_validated)

                self.assertIsNone(q.qualification_for_model_id(model_id))
                self.assertIs(q.experimental_printer_for_model_id(model_id), entry)
                self.assertIs(q.known_lan_printer_for_model_id(model_id), entry)
                self.assertIs(
                    q.printer_profile_for_tier(model_id, q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY),
                    entry,
                )
                self.assertIsNone(
                    q.printer_profile_for_tier(model_id, q.QUALIFICATION_TIER_QUALIFIED)
                )
                self.assertEqual(
                    q.chamber_light_type_for_model_id(
                        model_id, tier=q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY
                    ),
                    1,
                )
                self.assertEqual(q.normalize_experimental_model_id([model_id, str(model_id)]), model_id)
                self.assertEqual(q.normalize_known_lan_model_id([model_id]), model_id)
                self.assertIsNone(q.normalize_qualified_model_id([model_id]))

                # Every hardware_validated predicate must stay False for experimental models.
                self.assertFalse(q.is_control_hardware_validated(model_id, "2.5.3.1"))
                self.assertFalse(q.is_delete_hardware_validated(model_id, "2.5.3.1"))
                self.assertFalse(q.is_camera_hardware_validated(model_id, "2.5.3.1"))
                self.assertFalse(q.is_discovery_hardware_validated(model_id, "2.5.3.1"))
                self.assertFalse(q.is_light_hardware_validated(model_id, "2.5.3.1"))
                self.assertFalse(q.is_preview_hardware_validated(model_id, "2.5.3.1"))
                self.assertFalse(
                    q.is_start_hardware_validated(
                        model_id,
                        "2.5.3.1",
                        slot_map={0: 1},
                        materials={0: "PLA High Speed"},
                        auto_leveling=True,
                        vibration_compensation=False,
                        flow_calibration=False,
                    )
                )

                valid_info = {
                    "model": model_name,
                    "version": "2.5.3.1",
                    "state": "free",
                    "deviceId": "SyntheticExp01",
                    "modelId": model_id,
                    "modeId": str(model_id),
                }
                self.assertIsNone(
                    q.info_compatibility_issue(
                        model_id,
                        "SyntheticExp01",
                        valid_info,
                        tier=q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY,
                    )
                )
                # Under default qualified tier, experimental models are always outside_qualification.
                self.assertEqual(
                    q.info_compatibility_issue(model_id, "SyntheticExp01", valid_info),
                    "outside_qualification",
                )

        # Kobra X (20030) is rejected under experimental_readonly tier and lookup.
        self.assertIsNone(q.experimental_printer_for_model_id(20030))
        self.assertIsNone(q.normalize_experimental_model_id([20030]))
        self.assertEqual(q.normalize_known_lan_model_id([20030]), 20030)
        self.assertEqual(
            q.info_compatibility_issue(
                20030,
                "Synthetic01",
                {"model": "Anycubic Kobra X", "version": "2.0.2.8", "state": "free"},
                tier=q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY,
            ),
            "outside_qualification",
        )

    def test_experimental_firmware_shape_and_info_conflicts(self):
        for good in ("1.0.0", "2.5.3.1", "v2.3.5-beta_1", "x" * 80):
            with self.subTest(good=good):
                self.assertTrue(q.is_valid_firmware_string(good))
                self.assertTrue(
                    q.is_qualified_profile_firmware(
                        good, tier=q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY
                    )
                )
        for bad in ("", " ", " 2.5.3.1", "2.5.3.1 ", "2.5\n3.1", "\x1b[31m", "2.5.é", "x" * 81, 2531, True):
            with self.subTest(bad=bad):
                self.assertFalse(q.is_valid_firmware_string(bad))
                self.assertFalse(
                    q.is_qualified_profile_firmware(
                        bad, tier=q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY
                    )
                )
        self.assertTrue(
            q.is_qualified_profile_firmware(None, tier=q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY)
        )
        self.assertFalse(q.is_qualified_profile_firmware("2.5.3.1", tier="unknown"))

        base = {
            "model": "Anycubic Kobra S1",
            "version": "2.5.3.1",
            "state": "free",
            "deviceId": "SyntheticS1",
            "modelId": 20025,
            "modeId": "20025",
        }
        for missing in ("model", "version", "state"):
            with self.subTest(missing=missing):
                partial = {k: v for k, v in base.items() if k != missing}
                self.assertEqual(
                    q.info_compatibility_issue(
                        20025,
                        "SyntheticS1",
                        partial,
                        tier=q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY,
                    ),
                    "qualification_incomplete",
                )

        for conflict in (
            {**base, "model": "Anycubic Kobra 3"},
            {**base, "modelId": 20024},
            {**base, "modeId": "20030"},
            {**base, "deviceId": "OtherDev"},
            {**base, "version": ""},
            {**base, "version": "2.5\x00.1"},
            {**base, "state": ""},
        ):
            with self.subTest(conflict=conflict):
                self.assertEqual(
                    q.info_compatibility_issue(
                        20025,
                        "SyntheticS1",
                        conflict,
                        tier=q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY,
                    ),
                    "outside_qualification",
                )
        self.assertEqual(
            q.info_compatibility_issue(
                20099,
                "SyntheticS1",
                base,
                tier=q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY,
            ),
            "outside_qualification",
        )
        self.assertEqual(
            q.info_compatibility_issue(20025, "SyntheticS1", base, tier="bogus"),
            "outside_qualification",
        )

    def test_require_qualified_tier_gate(self):
        class StubConfig:
            def __init__(self, type_id, qualification_tier=q.QUALIFICATION_TIER_QUALIFIED):
                self.type_id = type_id
                self.qualification_tier = qualification_tier

        # Qualified Kobra X passes silently.
        q.require_qualified_tier(StubConfig(20030, q.QUALIFICATION_TIER_QUALIFIED), "light on")

        # Experimental, mismatched, or unknown tiers raise ProtocolError.
        for bad_cfg in (
            StubConfig(20025, q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY),
            StubConfig(20030, q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY),
            StubConfig(20025, q.QUALIFICATION_TIER_QUALIFIED),
            StubConfig(20030, "unknown"),
        ):
            with self.subTest(cfg=(bad_cfg.type_id, bad_cfg.qualification_tier)):
                with self.assertRaisesRegex(q.ProtocolError, "qualified hardware"):
                    q.require_qualified_tier(bad_cfg, "print start")

    def test_config_load_and_tier_validation(self):
        from _fs_helpers import write_private_text
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cert = write_private_text(root / "client.crt", "cert")
            key = write_private_text(root / "client.key", "key")

            base = {
                "host": "192.0.2.10",
                "type_id": 20030,
                "printer_id": "Synthetic01",
                "mqtt_username": "user",
                "mqtt_password": "password",
                "client_cert": str(cert),
                "client_key": str(key),
                "tls_sha256": "a" * 64,
            }

            def write_cfg(name, payload):
                return write_private_text(root / name, json.dumps(payload))

            # Legacy Kobra X config omitting qualification_tier defaults to "qualified".
            legacy = Config.load(write_cfg("legacy.json", base))
            self.assertEqual(legacy.qualification_tier, q.QUALIFICATION_TIER_QUALIFIED)
            self.assertEqual(legacy.type_id, 20030)

            # Explicit qualified Kobra X config loads cleanly.
            qualified = Config.load(
                write_cfg("qualified.json", {**base, "qualification_tier": "qualified"})
            )
            self.assertEqual(qualified.qualification_tier, q.QUALIFICATION_TIER_QUALIFIED)

            # Valid experimental_readonly configs for 20024-20029 load cleanly.
            for model_id in (20024, 20025, 20026, 20027, 20028, 20029):
                with self.subTest(model_id=model_id):
                    exp = Config.load(
                        write_cfg(
                            f"exp_{model_id}.json",
                            {
                                **base,
                                "type_id": model_id,
                                "qualification_tier": "experimental_readonly",
                            },
                        )
                    )
                    self.assertEqual(
                        exp.qualification_tier, q.QUALIFICATION_TIER_EXPERIMENTAL_READONLY
                    )
                    self.assertEqual(exp.type_id, model_id)

            # Mismatched or unknown tiers are rejected with ProtocolError.
            invalid_cases = (
                ("qualified on 20025", {**base, "type_id": 20025}),
                ("explicit qualified on 20025", {**base, "type_id": 20025, "qualification_tier": "qualified"}),
                ("experimental on Kobra X 20030", {**base, "type_id": 20030, "qualification_tier": "experimental_readonly"}),
                ("experimental on unknown 20099", {**base, "type_id": 20099, "qualification_tier": "experimental_readonly"}),
                ("unknown tier on 20030", {**base, "type_id": 20030, "qualification_tier": "unqualified"}),
                ("null tier on 20030", {**base, "type_id": 20030, "qualification_tier": None}),
                ("non-string tier", {**base, "type_id": 20030, "qualification_tier": True}),
            )
            for label, payload in invalid_cases:
                with self.subTest(case=label):
                    cfg_path = write_cfg(f"bad_{label.replace(' ', '_')}.json", payload)
                    with self.assertRaises(ProtocolError):
                        Config.load(cfg_path)


if __name__ == "__main__":
    unittest.main()
