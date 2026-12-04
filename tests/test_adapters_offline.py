"""Adapter logic that runs without the network: manual drop, and the regexes that decide which records count."""
import re
from datetime import date

from mflens.adapters import REGISTRY, load_configs
from mflens.adapters.custom import re_fortnight


def test_manual_drop_month_from_filename_only(tmp_path, monkeypatch):
    monkeypatch.setenv("MFLENS_RAW_DIR", str(tmp_path))
    d = tmp_path / "manual_drop" / "kotak"
    d.mkdir(parents=True)
    (d / "Kotak_Monthly_Portfolio_31-Oct-2026.xlsx").write_bytes(b"PK\x03\x04")
    (d / "Kotak_Monthly_Portfolio_31-Oct-2026.xlsx.url").write_text("https://www.kotakmf.com/Information/forms-and-downloads")
    (d / "portfolio_latest.xlsx").write_bytes(b"PK\x03\x04")          # no month in the name -> skipped, never guessed
    (d / "notes.txt").write_text("ignored")
    ad = REGISTRY["manual_drop"]({"amc_id": 1, "short_code": "kotak"}, load_configs()["kotak"])
    refs = ad.discover()
    assert [(r.month_end, r.url) for r in refs] == [(date(2026, 10, 31), "manual://kotak/Kotak_Monthly_Portfolio_31-Oct-2026.xlsx")]
    assert "kotakmf.com" in refs[0].label


def test_abakkus_record_rx_and_mid_month_exclusion():
    cfg = load_configs()["abakkus"]
    blob = ('"title":"Monthly Portfolio Disclosures","items":['
            '{"id":249,"title":"December 31, 2025","downloadUrl":null,"downloadMedia":{"id":232,"formats":{},'
            '"url":"/uploads/Abakkus_MF_MONTHLY_PORTFOLIO_31_12_2025_562986311e.xlsx"}},'
            '{"id":300,"title":"January 15, 2026","downloadUrl":null,"downloadMedia":{"id":300,'
            '"url":"/uploads/IN_MF_Abakkus_Flexi_Cap_PORTFOLIO_15_01_2026_e0dec5e991.xls"}},'
            '{"id":811,"title":"August 31, 2026","downloadUrl":null,"downloadMedia":{"id":1090,'
            '"url":"/uploads/Portfolio_Aug31_Monthly_a00d994a66.xls"}}]')
    found = [(m["title"], m["url"]) for m in re.finditer(cfg["item_rx"], blob, re.S)]
    assert len(found) == 3                                                    # "formats":{} must not stop the match
    kept = [t for t, _ in found if not re.search(cfg["exclude"], t)]
    assert kept == ["December 31, 2025", "August 31, 2026"]                  # mid-month entry dropped


def test_wealthco_rx_does_not_cross_records():
    cfg = load_configs()["wealthco"]
    blob = ('{\\"name\\":\\"Monthly - Fund A - Sep 30, 2026\\",\\"x\\":1},'      # record with no attachment
            '{\\"name\\":\\"Monthly - Fund B - Oct 31, 2026\\",\\"attachment\\":{\\"id\\":1,\\"url\\":\\"/uploads/B.xlsx\\"}}')
    found = [(m["title"], m["url"]) for m in re.finditer(cfg["item_rx"], blob, re.S)]
    assert found == [("Monthly - Fund B - Oct 31, 2026", "/uploads/B.xlsx")]


def test_fortnight_check_ignores_folder_names():
    assert re_fortnight("Fortnightly portfolio 15-Oct-2026.xlsx")
    assert not re_fortnight("Oct 2025 Monthly-Portfolio-Shriram-Mutual-Fund-Oct-2025.xls")
