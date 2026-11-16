#!/usr/bin/env python3
"""Guard DNS cleanup against accidental address, route or interface changes."""

import importlib.util
from pathlib import Path
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "roles/nuc_gateway/files/clean_compute_dns.py"
SPEC = importlib.util.spec_from_file_location("clean_compute_dns", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class CleanupTests(unittest.TestCase):
    def test_installer_dns_removal_preserves_dhcp_and_other_interfaces(self):
        original = {"network": {"version": 2, "ethernets": {
            "eno1np0": {"dhcp4": True, "critical": True,
                        "nameservers": {"addresses": ["10.22.255.254"]}},
            "eno2np1": {"optional": True}}}}
        expected = {"network": {"version": 2, "ethernets": {
            "eno1np0": {"dhcp4": True, "critical": True},
            "eno2np1": {"optional": True}}}}
        self.assertEqual(MODULE.cleaned(original), expected)
        self.assertEqual(original["network"]["ethernets"]["eno1np0"]["nameservers"]["addresses"],
                         ["10.22.255.254"])

    def test_cxl09_cleanup_preserves_static_address_route_and_search_domain(self):
        original = {"network": {"version": 2, "ethernets": {"eno1np0": {
            "addresses": ["10.0.0.9/16"],
            "routes": [{"to": "default", "via": "10.0.0.1"}],
            "nameservers": {"addresses": ["1.1.1.1", "8.8.8.8"], "search": ["scc.gatech.edu"]}}}}}
        expected = {"network": {"version": 2, "ethernets": {"eno1np0": {
            "addresses": ["10.0.0.9/16"],
            "routes": [{"to": "default", "via": "10.0.0.1"}],
            "nameservers": {"search": ["scc.gatech.edu"]}}}}}
        self.assertEqual(MODULE.cleaned(original), expected)
        self.assertEqual(MODULE.cleaned(expected), expected)

    def test_explicit_gateway_is_retained_while_retired_dns_is_removed(self):
        original = {"network": {"ethernets": {"eno1np0": {
            "nameservers": {"addresses": ["10.0.0.1", "1.1.1.1"]}}}}}
        cleaned = MODULE.cleaned(original, gateway="10.0.0.1")
        self.assertEqual(cleaned["network"]["ethernets"]["eno1np0"]["nameservers"]["addresses"], ["10.0.0.1"])
        self.assertEqual(original["network"]["ethernets"]["eno1np0"]["nameservers"]["addresses"], ["10.0.0.1", "1.1.1.1"])

    def test_unreviewed_dns_requires_review(self):
        original = {"network": {"ethernets": {"eno1np0": {
            "nameservers": {"addresses": ["10.0.0.99", "10.22.255.254"]}}}}}
        with self.assertRaises(ValueError):
            MODULE.cleaned(original)


if __name__ == "__main__":
    unittest.main()
